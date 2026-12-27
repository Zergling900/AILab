"""Stable topic IDs; projections, not file moves, implement merge and split."""

from __future__ import annotations
from . import host
import contextlib
import datetime
import json
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from .providers import DEFAULTS, validate


def uid():
    return uuid.uuid4().hex[:20]


def encode(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def clean(value, limit=96):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise ValueError(f"请填写 1–{limit} 个字符。")
    return value.strip()


def today():
    return int(datetime.datetime.combine(datetime.date.today(), datetime.time.min).timestamp())


SCHEMA = """
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=4000;
PRAGMA synchronous=NORMAL;
CREATE TABLE IF NOT EXISTS topics(
 id TEXT PRIMARY KEY,title TEXT NOT NULL,focus TEXT NOT NULL DEFAULT '',
 parent TEXT REFERENCES topics(id),relation TEXT NOT NULL DEFAULT 'root' CHECK(relation IN ('root','branch','merge')),
 created REAL NOT NULL,touched REAL NOT NULL,revision INTEGER NOT NULL DEFAULT 0,legacy TEXT UNIQUE,
 count INTEGER NOT NULL DEFAULT 0, pos INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tree ON topics(parent,relation);
CREATE TABLE IF NOT EXISTS source_imports(
 digest TEXT PRIMARY KEY,topic TEXT NOT NULL UNIQUE REFERENCES topics(id)
);
CREATE TABLE IF NOT EXISTS members(
 id TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id), name TEXT NOT NULL,provider TEXT NOT NULL,
 model TEXT NOT NULL,effort TEXT NOT NULL,enabled INTEGER NOT NULL,seq INTEGER NOT NULL,
 UNIQUE(topic,name COLLATE NOCASE)
);
CREATE TABLE IF NOT EXISTS messages(
 id INTEGER PRIMARY KEY,topic TEXT NOT NULL REFERENCES topics(id),author TEXT NOT NULL,
 kind TEXT NOT NULL,body TEXT NOT NULL,ts REAL NOT NULL,meta TEXT NOT NULL DEFAULT '{}',
 origin INTEGER, UNIQUE(topic,origin)
);
CREATE INDEX IF NOT EXISTS bytopic ON messages(topic,id);
CREATE INDEX IF NOT EXISTS last_request ON messages(topic,id) WHERE kind='user';
CREATE INDEX IF NOT EXISTS last_guide ON messages(topic,id) WHERE kind='guide';
CREATE INDEX IF NOT EXISTS reply_batch ON messages(topic,json_extract(meta,'$.batch'),id)
 WHERE kind IN ('answer','skip','error','notice');
CREATE TRIGGER IF NOT EXISTS msg_counts AFTER INSERT ON messages
 BEGIN UPDATE topics SET count=count+1,touched=max(touched,NEW.ts) WHERE id=NEW.topic; END;
CREATE TABLE IF NOT EXISTS refs(
 topic TEXT NOT NULL REFERENCES topics(id),mid INTEGER NOT NULL REFERENCES messages(id),PRIMARY KEY(topic,mid)
);
CREATE TABLE IF NOT EXISTS pins(
 topic TEXT NOT NULL REFERENCES topics(id),mid INTEGER NOT NULL REFERENCES messages(id),PRIMARY KEY(topic,mid)
);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY,topic TEXT NOT NULL REFERENCES topics(id),title TEXT NOT NULL,
 state TEXT NOT NULL, source INTEGER REFERENCES messages(id),ts REAL NOT NULL,summary TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS tasks_by_topic ON tasks(topic,state,id);
CREATE INDEX IF NOT EXISTS task_cursor ON tasks(topic,id);
CREATE INDEX IF NOT EXISTS task_updated ON tasks(topic,ts DESC);
CREATE TABLE IF NOT EXISTS approvals(
 id TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id), mid INTEGER REFERENCES messages(id),
 action TEXT NOT NULL,status TEXT NOT NULL, result TEXT NOT NULL DEFAULT '',ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS actions_by_topic ON approvals(topic,status);
CREATE INDEX IF NOT EXISTS acts_by_msg ON approvals(mid);
CREATE INDEX IF NOT EXISTS recent_decisions ON approvals(topic,ts DESC) WHERE status!='pending';
CREATE INDEX IF NOT EXISTS action_queue ON approvals(topic,(status='pending') DESC,ts DESC);
CREATE TABLE IF NOT EXISTS sessions(
 member TEXT PRIMARY KEY REFERENCES members(id),sid TEXT NOT NULL,model TEXT NOT NULL,
 turns INTEGER NOT NULL,last INTEGER NOT NULL,revision TEXT NOT NULL,usage TEXT NOT NULL,stamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS calls(
 id TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id),member TEXT NOT NULL REFERENCES members(id),
 batch TEXT NOT NULL,model TEXT NOT NULL,provider TEXT NOT NULL,effort TEXT NOT NULL,
 state TEXT NOT NULL, started REAL NOT NULL, ended REAL,chars INTEGER NOT NULL, resumed INTEGER NOT NULL,
 inp INTEGER, output INTEGER, cached INTEGER, error TEXT, mid INTEGER REFERENCES messages(id)
);
CREATE INDEX IF NOT EXISTS recent_calls ON calls(started);
CREATE INDEX IF NOT EXISTS topic_calls ON calls(topic,started);
CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,topic TEXT,action TEXT,payload TEXT,ts REAL);
CREATE TABLE IF NOT EXISTS file_versions(
 id INTEGER PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id),path TEXT NOT NULL, content BLOB, sha TEXT,
 source TEXT NOT NULL,ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS versions_by_path ON file_versions(topic,path,id);
PRAGMA user_version=1;
"""


class Store:
    def __init__(self, home):
        self.base = Path(home).expanduser().resolve()
        self.base.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.spaces = self.base / "projects"
        self.spaces.mkdir(mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.c = sqlite3.connect(
            self.base / "desk.sqlite3", check_same_thread=False, isolation_level=None
        )
        self.c.row_factory = sqlite3.Row
        if self.c.execute("PRAGMA user_version").fetchone()[0] > 1:
            raise ValueError("数据来自更新的 AILab3，请升级后再打开。")
        self.c.executescript(SCHEMA)
        from . import knowledge, memory

        self.fts = knowledge.init(self)
        memory.init(self)
        with self.tx():
            self.run(
                "UPDATE calls SET state='interrupted',ended=?,error='上次运行意外中断' WHERE state='running'",
                time.time(),
            )
            if not self.one("SELECT id FROM topics LIMIT 1"):
                self.new("研究手记")

    def close(self):
        with self.lock:
            self.c.close()

    @contextlib.contextmanager
    def tx(self):
        with self.lock:
            nested = self.c.in_transaction
            if not nested:
                self.c.execute("BEGIN IMMEDIATE")
            try:
                yield self
                if not nested:
                    self.c.commit()
            except BaseException:
                if not nested:
                    self.c.rollback()
                raise

    def one(self, sql, *args):
        with self.lock:
            r = self.c.execute(sql, args).fetchone()
            return dict(r) if r else None

    def all(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, args)]

    def run(self, sql, *args):
        with self.lock:
            return self.c.execute(sql, args).lastrowid

    def log(self, topic, action, **payload):
        self.run(
            "INSERT INTO events(topic,action,payload,ts) VALUES(?,?,?,?)",
            topic,
            action,
            encode(payload),
            time.time(),
        )

    def preference(self, key, default=None):
        row = self.one("SELECT value FROM preferences WHERE key=?", key)
        return json.loads(row["value"]) if row else default

    def set_pref(self, key, val):
        if key not in ("daily", "context", "theme", "session", "selected", "quotaLimit"):
            raise ValueError("未知设置")
        if key == "selected":
            self.topic(val)
        elif key == "session" and type(val) is not bool:
            raise ValueError("会话配置无效")
        elif key == "theme" and val not in ("light", "dark", "auto"):
            raise ValueError("主题无效")
        elif key in ("daily", "context", "quotaLimit"):
            lo, hi = {
                "daily": (0, 10000),
                "context": (3000, 48000),
                "quotaLimit": (0, 100),
            }[key]
            if type(val) is not int or not lo <= val <= hi:
                raise ValueError(f"请输入 {lo} 至 {hi} 的整数。")
        with self.tx():
            if key == "session" and not val:
                self.run("UPDATE sessions SET turns=-1")
            self.run("INSERT OR REPLACE INTO preferences VALUES(?,?)", key, encode(val))

    def settings(self):
        d = {
            "daily": 0,
            "context": 10000,
            "theme": "auto",
            "session": True,
            "quotaLimit": 0,
            "selected": "",
        }
        # Appearance plugins are loaded on demand, never with each conversation refresh.
        for row in self.all("SELECT * FROM preferences WHERE key!='appearance'"):
            try:
                value = json.loads(row["value"])
            except (ValueError, RecursionError):
                if row["key"] == "theme":
                    continue
                raise
            if row["key"] != "theme" or (
                isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9.-]{0,63}", value)
            ):
                d[row["key"]] = value
        return d

    def topic(self, tid):
        row = self.one("SELECT * FROM topics WHERE id=?", tid)
        if not row:
            raise ValueError("找不到这个课题。")
        return row

    def room(self, tid):
        self.topic(tid)
        folder = self.spaces / tid
        if host.linked(self.spaces) or host.linked(folder):
            raise ValueError("工作目录不能是符号链接。")
        folder.mkdir(mode=0o700, exist_ok=True)
        return folder

    def tree(self):
        return self.all("""SELECT t.id,title,parent,relation,touched,count,
          (legacy IS NOT NULL OR EXISTS(SELECT 1 FROM source_imports WHERE topic=t.id)) AS imported,
          (SELECT count(*) FROM approvals WHERE topic=t.id AND status='pending') AS pending,
          (SELECT count(*) FROM refs WHERE topic=t.id) AS inherited
          FROM topics t ORDER BY pos,created,id""")

    def members(self, tid):
        return self.all("SELECT * FROM members WHERE topic=? ORDER BY seq,id", tid)

    def add_member(self, tid, name, provider, model, effort="", enabled=True, mid=None):
        name = clean(name, 32)
        if not re.fullmatch(r"[\w.-]+", name) or name.lower() in (
            "all",
            "全体",
            "全部",
            "我",
            "所有人",
            "系统",
        ):
            raise ValueError("成员名请使用字母、数字、中文、点、下划线或短横线。")
        validate(provider, model, effort)
        if type(enabled) not in (int, bool):
            raise ValueError("成员开关无效")
        with self.tx():
            self.topic(tid)
            if self.one(
                "SELECT id FROM members WHERE topic=? AND name=? COLLATE NOCASE AND id!=?",
                tid,
                name,
                mid or "",
            ):
                raise ValueError("该成员名称已存在。")
            if mid:
                prev = self.one("SELECT * FROM members WHERE topic=? AND id=?", tid, mid)
                if not prev or prev["provider"] != provider:
                    raise ValueError("成员所属通道无效。")
                if (model, effort, name) != (prev["model"], prev["effort"], prev["name"]):
                    self.reset(tid, mid)
                self.run(
                    "UPDATE members SET name=?,model=?,effort=?,enabled=? WHERE id=?",
                    name,
                    model,
                    effort,
                    int(bool(enabled)),
                    mid,
                )
            else:
                n = len(self.members(tid))
                if n >= 40:
                    raise ValueError("每个课题最多 40 名成员。")
                mid = uid()
                self.run(
                    "INSERT INTO members VALUES(?,?,?,?,?,?,?,?)",
                    mid,
                    tid,
                    name,
                    provider,
                    model,
                    effort,
                    int(bool(enabled)),
                    n,
                )
        return mid

    def reset(self, tid, mid):
        self.run(
            "UPDATE sessions SET turns=-1 WHERE member IN (SELECT id FROM members WHERE id=? AND topic=?)",
            mid,
            tid,
        )

    def new(self, title, parent=None, focus="", legacy=None):
        title = clean(title)
        if not isinstance(focus, str) or len(focus) > 4000:
            raise ValueError("课题说明最多 4,000 字。")
        with self.tx():
            if parent:
                self.topic(parent)
            tid = uid()
            now = time.time()
            self.run(
                "INSERT INTO topics(id,title,focus,parent,relation,created,touched,legacy) VALUES(?,?,?,?,?,?,?,?)",
                tid,
                title,
                focus,
                parent,
                "branch" if parent else "root",
                now,
                now,
                legacy,
            )
            if parent:
                for m in self.members(parent):
                    self.add_member(tid, m["name"], m["provider"], m["model"], m["effort"], m["enabled"])
            else:
                for key, (name, model, effort) in DEFAULTS.items():
                    self.add_member(tid, name, key, model, effort, key != "deepseek")
            self.log(tid, "new", title=title, parent=parent)
            return tid

    def edit(self, tid, **fields):
        if fields.keys() - {"title", "focus"}:
            raise ValueError("无效课题字段。")
        with self.tx():
            info = self.topic(tid)
            title = clean(fields.get("title", info["title"]))
            focus = fields.get("focus", info["focus"])
            if not isinstance(focus, str) or len(focus) > 4000:
                raise ValueError("课题说明最多 4,000 字。")
            self.run(
                "UPDATE topics SET title=?,focus=?,revision=revision+1,touched=? WHERE id=?",
                title,
                focus.strip(),
                time.time(),
                tid,
            )
            self.log(tid, "edit", old={k: info[k] for k in fields}, fields=fields)

    def link(self, tid, parent, relation):
        with self.tx():
            old = self.topic(tid)
            if relation not in ("root", "branch", "merge") or (relation == "root") != (parent is None):
                raise ValueError("选择合并、设为子课题或分离。")
            x = parent
            while x:
                if x == tid:
                    raise ValueError("课题之间不能循环包含。")
                x = self.topic(x)["parent"]
            self.run(
                "UPDATE topics SET parent=?,relation=?,touched=? WHERE id=?",
                parent,
                relation,
                time.time(),
                tid,
            )
            self.run(
                "UPDATE topics SET revision=revision+1 WHERE id IN (?,?,?)",
                tid,
                parent,
                old["parent"],
            )
            self.log(tid, "link", parent=parent, relation=relation, old=[old["parent"], old["relation"]])

    def reorder(self, tid, target):
        with self.tx():
            a, b = self.topic(tid), self.topic(target)
            if a["parent"] != b["parent"] or tid == target:
                raise ValueError("仅同级课题可排序。")
            ids = [r["id"] for r in self.tree() if r["parent"] == a["parent"] and r["id"] != tid]
            ids.insert(ids.index(target), tid)
            self.c.executemany("UPDATE topics SET pos=? WHERE id=?", enumerate(ids))

    def scope(self, tid):
        """A merge is a reversible view. Child files and model sessions never change ownership."""
        rows = self.all(
            """WITH RECURSIVE scope(id) AS (SELECT id FROM topics WHERE id=?
          UNION SELECT t.id FROM topics t JOIN scope s ON t.parent=s.id WHERE t.relation='merge')
          SELECT id,revision FROM topics WHERE id IN scope ORDER BY id""",
            tid,
        )
        if not rows:
            raise ValueError("找不到这个课题。")
        return [x["id"] for x in rows], ",".join(x["id"] + "." + str(x["revision"]) for x in rows)

    def post(self, tid, author, kind, body, meta=None, ts=None, origin=None):
        return self.run(
            "INSERT INTO messages(topic,author,kind,body,ts,meta,origin) VALUES(?,?,?,?,?,?,?)",
            tid,
            author,
            kind,
            clean(body, 2_000_000),
            ts if ts is not None else time.time(),
            encode(meta or {}),
            origin,
        )

    def visible(self, tid, mid):
        scope, _ = self.scope(tid)
        qs = ",".join("?" for _ in scope)
        row = self.one(
            f"""SELECT * FROM messages WHERE id=? AND (topic IN ({qs}) OR
          EXISTS(SELECT 1 FROM refs WHERE topic IN ({qs}) AND mid=?))""",
            mid,
            *scope,
            *scope,
            mid,
        )
        if not row:
            raise ValueError("该记录不在当前课题。")
        row["meta"] = json.loads(row["meta"])
        return row

    def split(self, tid, ids, title):
        with self.tx():
            child = self.new(title, tid)
            self.reference(tid, child, ids)
            return child

    def reference(self, src, dst, ids):
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ValueError("一次可引用 1 至 100 条消息。")
        with self.tx():
            self.topic(dst)
            for mid in ids:
                r = self.visible(src, mid)
                if r["topic"] != dst:
                    self.run("INSERT OR IGNORE INTO refs VALUES(?,?)", dst, mid)
            self.run("UPDATE topics SET revision=revision+1,touched=? WHERE id=?", time.time(), dst)
            self.log(dst, "reference", source=src, ids=ids)

    def pin(self, tid, mid, on):
        with self.tx():
            self.visible(tid, mid)
            if on:
                self.run("INSERT OR IGNORE INTO pins VALUES(?,?)", tid, mid)
            else:
                self.run("DELETE FROM pins WHERE topic=? AND mid=?", tid, mid)
            self.run("UPDATE topics SET revision=revision+1 WHERE id=?", tid)

    def guide(self, tid):
        row = self.one("SELECT id FROM messages WHERE topic=? AND kind='guide' ORDER BY id DESC LIMIT 1", tid)
        return row["id"] if row else None

    def page(self, tid, before=None, after=None, limit=40, search="", clip=4000, *, timeline=False):
        """Seek by id, including explicitly shared records. Never OFFSET over the archive."""
        limit = max(1, min(int(limit), 80))
        if not isinstance(search, str) or len(search) > 180:
            raise ValueError("搜索词过长。")
        scope, _ = self.scope(tid)
        direction = "ASC" if after else "DESC"
        pivot = int(after or before or 9223372036854775807)
        op = ">" if after else "<"
        by_id = re.fullmatch(r"#(\d{1,16})", search.strip())
        ids = set()
        if self.fts and len(search) >= 3 and not by_id and "\x00" not in search:
            from .knowledge import literal_candidates

            ids.update(
                r["num"]
                for r in literal_candidates(self, scope, search, pivot, op, direction, limit + 1)
            )
        else:
            ids = self._simple_search(scope, search, by_id, direction, op, pivot, limit)
        if timeline and not (before or after or search):
            guide = self.guide(tid)
            if guide in ids and min(ids) < guide:
                result = self._fetch(tid, {k for k in ids if k >= guide}, after, limit, clip)
                result.update(more=True, archived=True)
                return result
        return self._fetch(tid, ids, after, limit, clip)

    def _simple_search(self, scope, search, by_id, direction, op, pivot, limit):
        ids = set()
        for source in scope:
            suffix = (
                " AND m.id=?" if by_id else " AND instr(lower(m.body),lower(?))>0" if search else ""
            )
            extra = [int(by_id[1])] if by_id else [search] if search else []
            for field, clause in [
                ("m.id", "messages m WHERE m.topic=?"),
                ("r.mid", "refs r JOIN messages m ON m.id=r.mid WHERE r.topic=?"),
            ]:
                q = f"SELECT {field} AS num FROM {clause} AND {field}{op}? {suffix} ORDER BY {field} {direction} LIMIT ?"
                ids.update(r["num"] for r in self.all(q, source, pivot, *extra, limit + 1))
        return ids

    def _fetch(self, tid, ids, after, limit, clip):
        if not ids:
            return {"messages": [], "more": False}
        chosen = sorted(ids, reverse=not after)[:limit]
        qs = ",".join("?" for _ in chosen)
        rows = self.all(
            f"""SELECT m.id,m.topic,m.kind,m.author,substr(m.body,1,?) AS body,length(m.body)>? AS clipped,
            m.ts,m.meta,m.origin,p.mid IS NOT NULL AS pinned,t.title AS topic_title
            FROM messages m JOIN topics t ON t.id=m.topic LEFT JOIN pins p ON p.topic=? AND p.mid=m.id
            WHERE m.id IN ({qs}) ORDER BY m.id""",
            clip,
            clip,
            tid,
            *chosen,
        )
        for r in rows:
            r["meta"] = json.loads(r["meta"])
            r["pinned"] = bool(r["pinned"])
            r["clipped"] = bool(r["clipped"])
        return {"messages": rows, "more": len(ids) > limit}

    def add_task(self, tid, title, mid=None, state="open", summary=""):
        self.topic(tid)
        if state not in ("open", "doing", "review", "done", "paused", "asking", "rejected"):
            raise ValueError("无效任务状态。")
        return self.run(
            "INSERT INTO tasks(topic,title,state,source,ts,summary) VALUES(?,?,?,?,?,?)",
            tid,
            clean(title, 250),
            state,
            mid,
            time.time(),
            summary[:1000],
        )

    def task_state(self, tid, task, state, summary=""):
        if state not in (
            "open",
            "doing",
            "review",
            "done",
            "paused",
            "asking",
            "rejected",
        ) or not self.one("SELECT id FROM tasks WHERE topic=? AND id=?", tid, task):
            raise ValueError("找不到任务或无效任务状态。")
        self.run(
            "UPDATE tasks SET state=?,ts=?,summary=CASE WHEN ?='' THEN summary ELSE ? END WHERE topic=? AND id=?",
            state,
            time.time(),
            summary,
            summary[:1000],
            tid,
            task,
        )
        self.log(tid, "task", id=task, state=state)

    def recent_exchange(self, tid):
        """Local excerpts only. Don't pair an unanswered request with an unrelated reply."""
        request = self.one(
            """SELECT id,substr(body,1,221) AS body,ts,json_extract(meta,'$.batch') AS batch,
               json_extract(meta,'$.lead') AS lead FROM messages
               WHERE topic=? AND kind='user' ORDER BY id DESC LIMIT 1""",
            tid,
        )
        replies = []
        if request and request["batch"]:
            # 8 recipients x 3 rounds, plus a possible stop or failed batch event.
            rows = self.all(
                """SELECT id,author,kind,substr(body,1,221) AS body,ts,
                   json_extract(meta,'$.part') AS part,
                   json_extract(meta,'$.member') AS member
                   FROM messages WHERE topic=? AND id>?
                   AND kind IN ('answer','skip','error','notice') AND json_extract(meta,'$.batch')=?
                   ORDER BY id DESC LIMIT 25""",
                tid,
                request["id"],
                request["batch"],
            )
            seen = set()
            for row in rows:
                if request["lead"] and row["part"] == "advice":
                    continue
                member = row.pop("member") or row["author"]
                if member not in seen:
                    replies.append(row)
                    seen.add(member)
        guide = self.guide(tid)
        if guide and request and request["id"] < guide:
            request, replies = None, []
        return {"request": request, "replies": replies, "guide": guide}

    def tasks(self, tid, *, active=False, before=None, limit=200):
        scope, _ = self.scope(tid)
        qs = ",".join("?" for _ in scope)
        where = "AND state!='done'" if active else ""
        return self.all(
            f"SELECT * FROM tasks WHERE topic IN ({qs}) AND id<? {where} ORDER BY id DESC LIMIT ?",
            *scope,
            before or 2**62,
            max(1, min(200, int(limit))),
        )

    def usage(self, tid=None):
        extra = " AND topic=?" if tid else ""
        return self.all(
            """SELECT provider,count(*) AS calls,sum(inp) AS input,sum(output) AS output,sum(cached) AS cached,
            sum(state='ok') AS succeeded,sum(inp IS NULL) AS unmetered,sum(resumed) AS resumed,sum(chars) AS chars
            FROM calls WHERE started>=?"""
            + extra
            + " GROUP BY provider",
            today(),
            *([tid] if tid else []),
        )

    def pins(self, tid, limit, clip):
        # A pin is a preference, not a permanent grant after two topics separate.
        scope, _ = self.scope(tid)
        qs = ",".join("?" for _ in scope)
        return self.all(
            f"""SELECT m.id,m.author,m.origin,substr(m.body,1,?) AS body
                          FROM pins p JOIN messages m ON p.mid=m.id WHERE p.topic=?
                          AND (m.topic IN ({qs}) OR p.mid IN (SELECT mid FROM refs WHERE topic IN ({qs})))
                          ORDER BY p.mid DESC LIMIT ?""",
            clip,
            tid,
            *scope,
            *scope,
            limit,
        )

    def summary(self, tid, compact=False):
        info = self.topic(tid)
        info["legacy"] = bool(info["legacy"])
        from .knowledge import cards

        if not compact:
            info.update(tasks=self.tasks(tid), cards=cards(self, tid))
        info.update(
            members=self.members(tid),
            pins=self.pins(tid, 40, 88),
            approvals=self.all(
                """SELECT id,mid,status,result,ts FROM approvals WHERE topic=?
                       ORDER BY status='pending' DESC,ts DESC LIMIT 100""",
                tid,
            ),
            usage=self.usage(tid),
            dir=str(self.room(tid)),
        )
        return info

    def reserve(self, member, batch, prompt, resumed):
        with self.tx():
            cap = self.preference("daily", 0)
            if (
                cap > 0
                and self.one("SELECT count(*) AS n FROM calls WHERE started>=?", today())["n"] >= cap
            ):
                raise ValueError("已达本地每日调用上限，明日恢复。")
            cid = uid()
            self.run(
                """INSERT INTO calls(id,topic,member,batch,model,provider,effort,state,started,chars,resumed)
                         VALUES(?,?,?,?,?,?,?,'running',?,?,?)""",
                cid,
                member["topic"],
                member["id"],
                batch,
                member["model"],
                member["provider"],
                member["effort"],
                time.time(),
                len(prompt),
                int(resumed),
            )
            return cid

    def finish(self, cid, state, usage, error="", mid=None):
        self.run(
            """UPDATE calls SET state=?,ended=?,inp=?,output=?,cached=?,error=?,mid=? WHERE id=?""",
            state,
            time.time(),
            usage.get("input"),
            usage.get("output"),
            usage.get("cached"),
            error[:500],
            mid,
            cid,
        )

    def context(self, tid, query, member, session=None, trace=None):
        from .packet import build

        return build(self, tid, query, member, session, trace)
