"""Reviewed project state. Immutable notes point back to the original messages."""

from __future__ import annotations
import re
import json
import time
from .store import clean, encode

TYPES = {
    "question": "待解问题",
    "hypothesis": "假设",
    "evidence": "证据",
    "decision": "决定",
    "risk": "异议",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge(
 id INTEGER PRIMARY KEY,topic TEXT NOT NULL REFERENCES topics(id),category TEXT NOT NULL,
 body TEXT NOT NULL,sources TEXT NOT NULL,ts REAL NOT NULL,
 previous INTEGER REFERENCES knowledge(id),active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS current_knowledge ON knowledge(topic,active,id);
CREATE INDEX IF NOT EXISTS knowledge_group ON knowledge(topic,active,category,id);
"""


def init(d):
    d.c.executescript(SCHEMA)
    # Search is a disposable projection over the source rows, never the canonical log.
    if d.one("SELECT 1 FROM sqlite_master WHERE name='terms'"):
        return True
    import sqlite3

    try:
        with d.tx():
            d.run("""CREATE VIRTUAL TABLE terms USING fts5(body,content='messages',content_rowid='id',
                      tokenize='trigram',detail=none,columnsize=0)""")
            d.run("""CREATE TRIGGER insert_terms AFTER INSERT ON messages BEGIN
                      INSERT INTO terms(rowid,body) VALUES(new.id,new.body); END""")
            d.run("INSERT INTO terms(terms) VALUES('rebuild')")
        return True
    except sqlite3.OperationalError:
        return False


def add(d, tid, category, body, sources, previous=None):
    if category not in TYPES or not isinstance(sources, list) or len(sources) > 12:
        raise ValueError("请选择状态类型，最多 12 条来源。")
    if category in ("evidence", "decision") and not sources:
        raise ValueError("证据与决定须关联至少一条原始记录。")
    sources = list(dict.fromkeys(int(n) for n in sources))
    with d.tx():
        d.topic(tid)
        for n in sources:
            d.visible(tid, n)
        if previous is not None and (
            type(previous) is not int
            or not d.one(
                "SELECT id FROM knowledge WHERE topic=? AND id=? AND active=1",
                tid,
                previous,
            )
        ):
            raise ValueError("找不到该状态条目，可能已被其他人修订。")
        key = d.run(
            "INSERT INTO knowledge(topic,category,body,sources,ts,previous) VALUES(?,?,?,?,?,?)",
            tid,
            category,
            clean(body, 1500),
            encode(sources),
            time.time(),
            previous,
        )
        # One replacement event covers both rows. Scope and native sessions remain valid.
        if previous is not None:
            retire(d, tid, previous)
        d.log(tid, "knowledge", id=key)
        return key


def retire(d, tid, key):
    with d.tx():
        if not d.one("SELECT id FROM knowledge WHERE topic=? AND id=? AND active=1", tid, key):
            raise ValueError("找不到该状态条目，可能已被其他人修订。")
        d.run("UPDATE knowledge SET active=0 WHERE topic=? AND id=?", tid, key)
        d.log(tid, "retire", id=key)


def cards(d, tid, active=True, limit=120, before=None, category=""):
    scope, _ = d.scope(tid)
    qs = ",".join("?" for _ in scope)
    if category and category not in TYPES:
        raise ValueError("未知的研究条目类型。")
    where = "AND category=?" if category else ""
    rows = d.all(
        f"""SELECT * FROM knowledge WHERE topic IN ({qs}) AND active=? AND id<? {where} ORDER BY id DESC LIMIT ?""",
        *scope,
        int(active),
        before or 2**62,
        *([category] if category else []),
        max(1, min(300, int(limit))),
    )
    for r in rows:
        r["sources"] = json.loads(r["sources"])
    return rows


def source(d, tid, kid, mid):
    # An explicit user-created card may still refer to the original source after
    # a later detach. Navigate there without injecting the source into this topic.
    card = d.one("SELECT sources FROM knowledge WHERE id=? AND topic=?", kid, tid)
    if not card or mid not in json.loads(card["sources"]):
        raise ValueError("这条记录未关联到该条目。")
    return d.one("SELECT topic FROM messages WHERE id=?", mid)["topic"]


def words(s):
    parts = re.findall(r"[a-z0-9][a-z0-9._-]{2,}|[\u3400-\u9fff]{2,}", s.lower())
    return {
        x for w in parts for x in ([w] if w.isascii() else [w[i : i + 2] for i in range(len(w) - 1)])
    }


CARD = re.compile(r"(?<![a-zA-Z0-9_])K([1-9][0-9]{0,12})(?![a-zA-Z0-9_])")


def brief(d, tid, query, budget, trace, keys, resumed=False, known=()):
    """Explicit IDs first. Keep stale versions accessible but clearly labelled."""
    requested = list(dict.fromkeys(int(n) for n in CARD.findall(query)))[:5]
    latest = cards(d, tid, limit=60)
    if not latest and not requested:
        return ""
    scope, _ = d.scope(tid)
    qs = ",".join("?" for _ in scope)
    picked = {}
    successors = {}
    for kid in requested:
        if kid in trace["cards"]:
            continue
        row = d.one(f"SELECT * FROM knowledge WHERE id=? AND topic IN ({qs})", kid, *scope)
        if row:
            row["sources"] = json.loads(row["sources"])
            picked[kid] = row
            if not row["active"]:
                successor = d.one(
                    """WITH RECURSIVE successors(id) AS (
                    SELECT id FROM knowledge WHERE previous=? UNION
                    SELECT k.id FROM knowledge k JOIN successors s ON k.previous=s.id)
                    SELECT * FROM knowledge WHERE id IN successors AND active=1 AND topic=? LIMIT 1""",
                    kid,
                    row["topic"],
                )
                if successor:
                    successor["sources"] = json.loads(successor["sources"])
                    successors[kid] = successor
        else:
            trace["missing"].append("K" + str(kid))
    for successor in successors.values():
        if successor["id"] not in trace["cards"]:
            picked.setdefault(successor["id"], successor)
    # Quoted terms are a deliberate lookup. Only consult older cards if the
    # latest set is full. No background embedding calls or secondary corpus.
    if len(latest) == 60:
        boundary = latest[-1]["id"]
        for key in keys:
            for row in d.all(
                f"""SELECT * FROM knowledge WHERE topic IN ({qs}) AND active=1 AND id<?
                     AND instr(lower(body),lower(?))>0 ORDER BY id DESC LIMIT 3""",
                *scope,
                boundary,
                key,
            ):
                row["sources"] = json.loads(row["sources"])
                latest.append(row)
    # Keep decisions and objections visible even after a long run of routine entries.
    if not resumed and len(latest) >= 60:
        for category in ("risk", "decision"):
            for row in cards(d, tid, limit=3, category=category):
                if all(c["id"] != row["id"] for c in latest):
                    latest.append(row)
    want = words(query[:600])

    def rank(row):
        hits = min(12, len(want & words(row["body"][:400])))
        quoted = any(k.lower() in row["body"].lower() for k in keys)
        return (
            int(quoted),
            hits,
            2 if row["category"] in ("risk", "decision") else int(row["category"] == "question"),
            row["id"],
        )

    ranked = sorted(latest, key=rank, reverse=True)
    if not resumed:
        # Preserve a current decision and a contrary view, even when a queue
        # of superficially similar routine entries would displace them.
        for cat in ("decision", "risk"):
            key_row = next(
                (r for r in ranked if r["category"] == cat and r["id"] not in trace["cards"]), None
            )
            if key_row:
                picked.setdefault(key_row["id"], key_row)
    for row in ranked:
        if row["id"] in trace["cards"]:
            continue
        quoted, hits = rank(row)[:2]
        if resumed and not quoted and (not hits or row["id"] in known):
            continue
        picked.setdefault(row["id"], row)
        if len(picked) >= 7:
            break
    lines = []
    reserved = set(picked).intersection(requested + [r["id"] for r in successors.values()])
    for kid, r in picked.items():
        refs = " ".join("#" + str(n) for n in r["sources"])
        status = "〔已归档〕" if not r["active"] else ""
        if not r["active"]:
            successor = successors.get(kid)
            if successor:
                status = f"〔已归档，以 K{successor['id']} 为准〕"
        elif r["previous"]:
            status = f"〔取代 K{r['previous']}〕"
        lead = f"K{kid} {status if not r['active'] else ''}{TYPES[r['category']]} {refs} "
        tail = status if r["active"] else ""
        share = budget // len(reserved) if kid in reserved else budget
        reserved.discard(kid)
        cap = min(900 if kid in requested else 248, share - len(lead) - len(tail) - 1)
        if cap < 15:
            if kid in requested:
                trace["missing"].append("K" + str(kid))
            continue
        txt = r["body"] if len(r["body"]) <= cap else r["body"][: cap - 1] + "…"
        if len(r["body"]) > cap and "memory" in trace:
            trace["memory"]["clipped"].append(f"K{kid}")
        line = lead + txt + tail
        budget -= len(line) + 1
        lines.append(line)
        trace["cards"].append(kid)
    return "\n".join(lines)


def literal_candidates(d, scope, term, pivot, op, direction, limit):
    grams = list(dict.fromkeys(term[i : i + 3] for i in range(len(term) - 2)))[:10]
    query = " AND ".join('"' + g.replace('"', '""') + '"' for g in grams)
    qs = ",".join("?" for _ in scope)
    return d.all(
        f"""SELECT f.rowid AS num FROM terms f JOIN messages m ON f.rowid=m.id
              WHERE terms MATCH ? AND f.rowid{op}? AND (m.topic IN ({qs}) OR f.rowid IN
              (SELECT mid FROM refs WHERE topic IN ({qs}))) AND instr(lower(m.body),lower(?))>0
              ORDER BY f.rowid {direction} LIMIT ?""",
        query,
        pivot,
        *scope,
        *scope,
        term,
        limit,
    )
