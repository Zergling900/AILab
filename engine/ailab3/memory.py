"""Small, versioned research changes. A receipt means delivered, never believed."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import time

from .knowledge import TYPES
from .store import clean

# Journal rows contain pointers, not copies of papers, prompts or private text.
# The two lanes let corrections overtake new material without losing the latter.
SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_changes(
 seq INTEGER PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id),
 urgent INTEGER NOT NULL, kind TEXT NOT NULL, ref INTEGER NOT NULL, prior INTEGER
);
CREATE INDEX IF NOT EXISTS changes_by_scope ON memory_changes(topic,urgent,seq);
CREATE INDEX IF NOT EXISTS changes_by_version ON memory_changes(topic,seq);
CREATE INDEX IF NOT EXISTS changes_by_record ON memory_changes(kind,ref,seq);
CREATE INDEX IF NOT EXISTS successor ON knowledge(previous) WHERE previous IS NOT NULL;
CREATE TABLE IF NOT EXISTS memory_receipts(
 member TEXT PRIMARY KEY REFERENCES members(id), scope TEXT NOT NULL,
 urgent INTEGER NOT NULL, regular INTEGER NOT NULL, stamp REAL NOT NULL,
 seen TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS member_memos(
 member TEXT PRIMARY KEY REFERENCES members(id), scope TEXT NOT NULL,
 body TEXT NOT NULL, version INTEGER NOT NULL, stamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS user_brief(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),body TEXT NOT NULL,
 version INTEGER NOT NULL, stamp REAL NOT NULL
);
CREATE TRIGGER IF NOT EXISTS remember_card AFTER INSERT ON knowledge
BEGIN
 INSERT INTO memory_changes(topic,urgent,kind,ref,prior)
 VALUES (NEW.topic,NEW.previous IS NOT NULL OR NEW.category IN ('decision','risk'),'K',NEW.id,NEW.previous);
END;
CREATE TRIGGER IF NOT EXISTS remember_retirement AFTER UPDATE OF active ON knowledge
WHEN OLD.active=1 AND NEW.active=0 AND NOT EXISTS (SELECT 1 FROM knowledge WHERE previous=OLD.id)
BEGIN
 INSERT INTO memory_changes(topic,urgent,kind,ref) VALUES(OLD.topic,1,'retire',OLD.id);
END;
CREATE TRIGGER IF NOT EXISTS remember_task AFTER INSERT ON tasks
BEGIN
 INSERT INTO memory_changes(topic,urgent,kind,ref) VALUES(NEW.topic,0,'T',NEW.id);
END;
CREATE TRIGGER IF NOT EXISTS remember_task_change AFTER UPDATE OF state,summary,title ON tasks
WHEN NEW.state!=OLD.state OR NEW.summary!=OLD.summary OR NEW.title!=OLD.title
BEGIN
 INSERT INTO memory_changes(topic,urgent,kind,ref) VALUES(NEW.topic,0,'T',NEW.id);
END;
"""


def init(d):
    d.c.executescript(SCHEMA)
    with d.tx():
        if "seen" not in {r["name"] for r in d.all("PRAGMA table_info(memory_receipts)")}:
            d.run("ALTER TABLE memory_receipts ADD COLUMN seen TEXT NOT NULL DEFAULT '[]'")
        # A pre-0.3 database starts at a baseline. Do not invent past withdrawal dates.
        if not d.one("SELECT 1 FROM memory_changes LIMIT 1"):
            d.run("""INSERT INTO memory_changes(topic,urgent,kind,ref,prior)
                  SELECT topic,category IN ('risk','decision'),'K',id,previous FROM knowledge
                  WHERE active=1 ORDER BY id""")
            d.run("""INSERT INTO memory_changes(topic,urgent,kind,ref)
                  SELECT topic,0,'T',id FROM tasks ORDER BY id""")


def profile(d):
    return d.one("SELECT body,version,stamp FROM user_brief WHERE singleton=1") or dict(
        body="", version=0, stamp=0
    )


def _body(body, limit):
    if not isinstance(body, str):
        raise ValueError("请填写文字。")
    return clean(body, limit) if body.strip() else ""


def _check(record, version):
    if type(version) is not int or record["version"] != version:
        raise ValueError("这份记忆已经更新，请重新打开后核对。")


def set_profile(d, body, version):
    with d.tx():
        old = profile(d)
        _check(old, version)
        body = _body(body, 320)
        if old["body"] != body:
            d.run(
                "INSERT OR REPLACE INTO user_brief VALUES(1,?,?,?)",
                body,
                version + 1,
                time.time(),
            )
        return profile(d)


def scope_key(ids):
    return hashlib.sha256(",".join(ids).encode()).hexdigest()[:32]


def memo(d, tid, mid, scope=None):
    if not d.one("SELECT id FROM members WHERE topic=? AND id=?", tid, mid):
        raise ValueError("找不到本课题的成员。")
    scope = scope or scope_key(d.scope(tid)[0])
    item = d.one("SELECT body,version,stamp,scope FROM member_memos WHERE member=?", mid)
    if not item:
        return dict(body="", version=0, stamp=0, scope=scope, held=False)
    held = bool(item["body"]) and item["scope"] != scope
    return {**item, "scope": scope, "held": held}


def set_memo(d, tid, mid, body, version, scope):
    with d.tx():
        old = memo(d, tid, mid)
        _check(old, version)
        if old["scope"] != scope:
            raise ValueError("课题范围已变，请重新核对成员备忘。")
        body = _body(body, 480)
        if old["body"] != body or old["held"]:
            d.run(
                "INSERT OR REPLACE INTO member_memos VALUES(?,?,?,?,?)",
                mid,
                scope,
                body,
                version + 1,
                time.time(),
            )
        return memo(d, tid, mid)


@dataclass(frozen=True)
class View:
    ids: tuple
    key: str
    head: int
    about: dict

    @classmethod
    def read(cls, d, tid):
        ids = tuple(d.scope(tid)[0])
        qs = ",".join("?" for _ in ids)
        head = d.one(f"SELECT max(seq) AS n FROM memory_changes WHERE topic IN ({qs})", *ids)["n"] or 0
        return cls(ids, scope_key(ids), head, profile(d))

    def receipt(self, d, mid):
        return d.one(
            "SELECT urgent,regular,stamp,seen FROM memory_receipts WHERE member=? AND scope=?",
            mid,
            self.key,
        )

    def capture(self, d, tid, mid):
        personal = memo(d, tid, mid, self.key)
        receipt = self.receipt(d, mid)
        return Bundle(self, personal, receipt)


def status(d, tid):
    with d.lock:
        view = View.read(d, tid)
        people = []
        for m in d.members(tid):
            r = view.receipt(d, m["id"])
            p = d.one(
                "SELECT version,scope,length(body) AS n FROM member_memos WHERE member=?",
                m["id"],
            )
            people.append(
                dict(
                    id=m["id"],
                    version=min(r["urgent"], r["regular"]) if r else None,
                    stamp=r["stamp"] if r else None,
                    memo=p["version"] if p and p["n"] else 0,
                    held=bool(p and p["n"] and p["scope"] != view.key),
                )
            )
        return dict(version=view.head, members=people)


def acknowledge(d, mid, scope, trace, stamp, resumed=False):
    # Runs in the transaction which writes the final answer. Never use the
    # current MAX(seq): changes during inference belong to the next packet.
    sync = trace["memory"]
    # The short native session may reuse fully delivered immutable cards. Do
    # not transfer this cache to a new session, or treat an excerpt as complete.
    old = (
        d.one("SELECT seen FROM memory_receipts WHERE member=? AND scope=?", mid, scope)
        if resumed
        else None
    )
    seen = json.loads(old["seen"]) if old else []
    for n in trace["cards"]:
        if n not in seen and f"K{n}" not in sync["clipped"]:
            seen.append(n)
    d.run(
        "INSERT OR REPLACE INTO memory_receipts(member,scope,urgent,regular,stamp,seen) VALUES(?,?,?,?,?,?)",
        mid,
        scope,
        sync["urgent"],
        sync["regular"],
        stamp,
        json.dumps(seen[-80:]),
    )


def _changes(d, view, urgent, after):
    qs = ",".join("?" for _ in view.ids)
    return d.all(
        f"""SELECT m.seq,m.kind,m.ref,m.prior,k.category,k.active,k.sources,k.body,
            t.title,t.state,t.summary,t.topic AS task_topic
        FROM memory_changes m
        LEFT JOIN knowledge k ON m.kind='K' AND k.id=m.ref
        LEFT JOIN tasks t ON m.kind='T' AND t.id=m.ref
        WHERE m.topic IN ({qs}) AND m.urgent=? AND m.seq>? AND m.seq<=?
        AND (m.kind!='T' OR NOT EXISTS (
          SELECT 1 FROM memory_changes n WHERE n.kind='T' AND n.ref=m.ref AND n.seq>m.seq AND n.seq<=?
        ))
        ORDER BY m.seq LIMIT 19""",
        *view.ids,
        urgent,
        after,
        view.head,
        view.head,
    )


def _describe(row, tid):
    n = row["ref"]
    if row["kind"] == "retire":
        return f"K{n} 已归档，停止沿用。", ""
    if row["kind"] == "T":
        label = "关联课题只读 " if row["task_topic"] != tid else ""
        brief = row["title"] + (" · " + row["summary"] if row["summary"] else "")
        return f"T{n} {label}{row['state']}", brief
    prefix = f"K{row['prior']} 已由 " if row["prior"] else ""
    prefix += f"K{n}"
    if not row["active"]:
        return (prefix + " 取代，后者也已失效。" if row["prior"] else prefix + " 已失效。"), ""
    if row["prior"]:
        prefix += " 取代"
    refs = " ".join(f"#{x}" for x in json.loads(row["sources"]))
    return f"{prefix} {TYPES[row['category']]} {refs}".rstrip(), row["body"]


@dataclass(frozen=True)
class Bundle:
    view: View
    personal: dict
    receipt: dict | None

    @property
    def identity(self):
        # A profile change or withdrawing a memo must shed old native context.
        return f"/memory1/{self.view.about['version']}/{self.personal['version']}"

    @property
    def known_cards(self):
        return set(json.loads(self.receipt["seen"])) if self.receipt else set()

    def render(self, d, tid, resumed, limit, trace, explicit_k, explicit_t):
        head = self.view.head
        base = self.receipt is None
        before = self.receipt or dict(urgent=head, regular=head)
        info = dict(
            version=head,
            baseline=base,
            previous=min(before["urgent"], before["regular"]),
            memoVersion=self.personal["version"],
            changes=[],
            clipped=[],
            profile=False,
            memo=False,
        )
        trace["memory"] = info
        personal = []
        if not resumed:
            if self.view.about["body"]:
                personal.append("用户自述（跨课题偏好，不作证据）\n" + self.view.about["body"])
                info["profile"] = True
            if self.personal["body"] and not self.personal["held"]:
                personal.append(
                    "本成员备忘（待核，不作证据，不得转述备忘原文）\n" + self.personal["body"]
                )
                info["memo"] = True
        lines = []
        # Fresh/expired clients also need the public baseline in packet.build.
        # A compact change notice is additional; explicit source text has its own budget.
        budget = min(1750, limit // 4)
        if personal and (explicit_k or explicit_t):
            budget = min(budget, max(420, limit // 6))
        for name, lane in (("urgent", 1), ("regular", 0)):
            cursor = before[name]
            info[name] = head
            if cursor >= head:
                continue
            rows = _changes(d, self.view, lane, cursor)
            for i, row in enumerate(rows):
                n = row["ref"]
                task = row["kind"] == "T"
                title, body = _describe(row, tid)
                requested = n in (explicit_t if task else explicit_k)
                room = min((460 if task else 900) if requested else 330, budget - len(title) - 2)
                if i >= 18 or room < min(68, len(body)):
                    # This can never be a sequence number belonging to an unrelated topic.
                    info[name] = cursor
                    break
                if len(body) > room:
                    body = body[: room - 1] + "…"
                    info["clipped"].append(("T" if task else "K") + str(n))
                line = title + (" " + body if body else "")
                lines.append(line)
                budget -= len(line) + 1
                cursor = row["seq"]
                info["changes"].append(cursor)
                if row["kind"] != "retire" and (task or row["active"]):
                    seen = trace["tasks" if task else "cards"]
                    if n not in seen:
                        seen.append(n)
        info["through"] = min(info["urgent"], info["regular"])
        pending = info["through"] < head
        if lines or pending:
            label = f"课题变更 v{info['previous']}→v{head}（以新版本为准，省略号表示节选）"
            if pending:
                label += "〔仍有变更待递交，勿认定完整〕"
            lines.insert(0, label)
        return "\n".join(lines), "\n".join(personal)
