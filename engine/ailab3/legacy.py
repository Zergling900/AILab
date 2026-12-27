"""One-way import. No old engine, shell, plugins or sessions are executed."""

from __future__ import annotations
from . import host
import hashlib
import json
import math
from pathlib import Path
from .store import encode, clean

STATES = {
    "open": "open",
    "claim": "doing",
    "question": "asking",
    "answer": "doing",
    "report": "review",
    "accept": "done",
    "reject": "rejected",
    "pause": "paused",
}


def read(f):
    if not f.is_file() or host.linked(f) or f.stat().st_size > 8_000_000:
        raise ValueError(f"无法安全读取 {f.name}。")
    try:
        raw = f.read_bytes()
        value = json.loads(raw)
    except (ValueError, OSError) as exc:
        raise ValueError(f"{f.name} 无法读取，请检查 JSON 格式。") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{f.name} 不是一条记录。")
    return value, raw


def parts(base):
    if not base.is_absolute() or host.linked(base) or not base.is_dir():
        raise ValueError("请选择 AILab2 课题目录。")
    group_dirs = [base]
    children = base / "Sub"
    if children.is_dir() and not host.linked(children):
        group_dirs += sorted(
            x for x in children.iterdir() if not host.linked(x) and (x / ".ailab2/group.json").is_file()
        )
    for p in group_dirs:
        meta = p / ".ailab2"
        if host.linked(meta) or not meta.is_dir() or host.linked(meta / "records"):
            raise ValueError("请选择内含 .ailab2/group.json 的旧课题文件夹，不能使用符号链接。")
        cfg, raw = read(meta / "group.json")
        key = clean(cfg.get("id") or p.name, 200)
        title = clean(cfg.get("title") or p.name, 220)
        yield p, cfg, hashlib.sha256(key.encode()).hexdigest(), title[:96], raw


def scan(store, path, commit=False, fingerprint="", root_title=None):
    base = Path(path)
    out = []
    digest = hashlib.sha256()
    parent = None
    for p, cfg, key, title, raw in parts(base):
        digest.update(raw)
        prev = store.one("SELECT id FROM topics WHERE legacy=?", key)
        if prev and commit:
            raise ValueError(f"课题「{title}」已导入，不重复写入。")
        if commit:
            tid = store.new(root_title if root_title and not parent else title, parent, legacy=key)
            if not parent:
                parent = tid
        people = {
            str(m["id"]): str(m.get("name") or m["id"])
            for m in cfg.get("members", [])
            if isinstance(m, dict) and m.get("id")
        }
        people["user"] = "我"
        task_ids = {}
        seen = set()
        total = 0
        records = p / ".ailab2/records"
        # Older empty groups may have no records directory yet.
        if records.exists() and not records.is_dir():
            raise ValueError("旧课题的记录目录异常。")

        def order(f):
            return (0, int(f.stem)) if f.stem.isdecimal() else (1, f.name)

        for fp in sorted(records.glob("*.json"), key=order):
            r, raw = read(fp)
            digest.update(hashlib.sha256(raw).digest())
            n = r.get("n")
            if type(n) != int or not 1 <= n <= 2**62 or n in seen:
                raise ValueError(f"{fp.name} 编号无效或重复。")
            seen.add(n)
            total += len(raw)
            txt = r.get("body")
            if not isinstance(txt, str) or len(txt) > 2_000_000 or "\0" in txt:
                raise ValueError(f"{fp.name} 原文异常。")
            ts = r.get("at", 0)
            if type(ts) not in (int, float) or not math.isfinite(ts):
                raise ValueError(f"{fp.name} 时间异常。")
            if not commit:
                continue
            author = str(r.get("author", "未知"))
            meta = {
                k: r[k]
                for k in (
                    "title",
                    "vol",
                    "task",
                    "op",
                    "refs",
                    "corrects",
                    "author",
                    "kind",
                    "to",
                    "assignee",
                    "needs_user",
                )
                if k in r
            }
            for field in ("to", "refs", "corrects"):
                data = meta.get(field)
                if field in meta and not isinstance(data, list):
                    meta[field] = []
            meta["legacy"] = True
            mid = store.run(
                """INSERT INTO messages(topic,author,kind,body,ts,meta,origin) VALUES(?,?,?,?,?,?,?)""",
                tid,
                people.get(author, author)[:120],
                "user" if author == "user" else "archive",
                txt,
                ts,
                encode(meta),
                n,
            )
            task, op = r.get("task"), r.get("op")
            if isinstance(task, str) and task and op in STATES:
                if op == "open":
                    task_ids[task] = store.add_task(
                        tid,
                        (task + " · " + str(r.get("title") or txt or "旧任务"))[:248],
                        mid,
                        STATES[op],
                    )
                elif task in task_ids:
                    store.task_state(tid, task_ids[task], STATES[op])
        out.append(
            {
                "title": title,
                "records": len(seen),
                "bytes": total,
                "members": list(people.values())[:-1],
                "existing": prev and prev["id"],
            }
        )
    value = digest.hexdigest()
    if commit and value != fingerprint:
        raise ValueError("预览后旧课题发生变化，请重新预览。")
    return {"topics": out, "fingerprint": value, "id": parent}


def import_legacy(store, path, fingerprint, root_title=None):
    with store.tx():
        return scan(store, path, True, fingerprint, root_title)
