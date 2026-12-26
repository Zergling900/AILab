"""Project-local text files. An agent never receives a shell handle or a destination outside a topic."""

from __future__ import annotations
import contextlib
import hashlib
import json
import os
import re
import stat
import time
import zlib
from pathlib import Path
from .store import clean, uid, encode

MAX_TEXT = 384_000


def local_name(raw):
    raw = clean(raw, 280)
    parts = raw.split("/")
    if (
        len(parts) > 9
        or any(
            not part or part.startswith((".", "~")) or part != part.strip() or len(part.encode()) > 200
            for part in parts
        )
        or re.search(r"[\x00-\x1f\\:]", raw)
    ):
        raise ValueError("仅支持课题内非隐藏的相对路径。")
    return raw


def listing(room, depth=8, limit=240):
    out = []
    for base, dirs, files in os.walk(room, followlinks=False):
        p = Path(base)
        dirs[:] = (
            [
                x
                for x in sorted(dirs)
                if not x.startswith(".")
                and x not in ("node_modules", "__pycache__", "target")
                and not (p / x).is_symlink()
            ]
            if len(p.relative_to(room).parts) < depth
            else []
        )
        for file in sorted(files):
            f = p / file
            if file.startswith(".") or f.is_symlink() or not f.is_file():
                continue
            try:
                info = f.stat()
                out.append(dict(path=str(f.relative_to(room)), size=info.st_size, ts=info.st_mtime))
            except OSError:
                continue
            if len(out) >= limit:
                return out
    return out


def locate(room, path):
    path = local_name(path)
    with parent_fd(room, path) as (fd, name):
        if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
            raise ValueError("仅能定位课题目录中的普通文件。")
    return room / path


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest() if text is not None else "absent"


def history_value(text):
    """Keep short/incompressible versions as ordinary SQLite text."""
    raw = text.encode()
    if len(raw) > 1024:
        packed = zlib.compress(raw, level=3)
        if len(packed) * 10 < len(raw) * 9:
            return packed
    return text


def read_version(row):
    value = row["content"]
    if isinstance(value, bytes):
        decoder = zlib.decompressobj()
        value = decoder.decompress(value, MAX_TEXT + 1)
        if not decoder.eof or len(value) > MAX_TEXT or decoder.unused_data:
            raise ValueError("历史版本损坏，保持文件原样。")
        value = value.decode("utf-8")
    if digest(value) != row["sha"]:
        raise ValueError("历史版本校验失败，保持文件原样。")
    return value


@contextlib.contextmanager
def parent_fd(room, path, create=False):
    parts = local_name(path).split("/")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(room, flags)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd, parts[-1]
    finally:
        os.close(fd)


def text_at(parent, name):
    try:
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    except FileNotFoundError:
        return None
    with os.fdopen(f, "rb") as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_TEXT:
            raise ValueError("仅能编辑独立的 UTF-8 文本文件，大小上限 384 KB。")
        raw = src.read(MAX_TEXT + 1)
        if len(raw) > MAX_TEXT or b"\x00" in raw:
            raise ValueError("此文件不能作为文本打开。")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("仅支持 UTF-8 文本文件。") from None


def read_text(room, path):
    try:
        with parent_fd(room, path) as (fd, name):
            return text_at(fd, name)
    except FileNotFoundError:
        return None


def write_text(store, tid, path, content, expected, source):
    path = local_name(path)
    if not isinstance(content, str) or len(content.encode()) > MAX_TEXT or "\x00" in content:
        raise ValueError("请提供小于 384 KB 的 UTF-8 文本。")
    if not content.strip():
        raise ValueError("不能把文件清空。")
    room = store.room(tid)
    with store.tx(), parent_fd(room, path, True) as (fd, name):
        old = text_at(fd, name)
        if digest(old) != expected:
            raise ValueError("文件已经变化。请重新读取，避免覆盖新内容。")
        if old == content:
            return digest(old)
        if old is not None:
            store.run(
                "INSERT INTO file_versions(topic,path,content,sha,source,ts) VALUES(?,?,?,?,?,?)",
                tid,
                path,
                history_value(old),
                digest(old),
                source,
                time.time(),
            )
        temp = ".draft-" + uid()
        raw = os.open(temp, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        with os.fdopen(raw, "wb") as f:
            if (
                old is not None
                and os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode & stat.S_IXUSR
            ):
                os.fchmod(f.fileno(), 0o700)
            f.write(content.encode())
            f.flush()
            os.fsync(f.fileno())
        if digest(text_at(fd, name)) != expected:
            raise ValueError("保存前检测到其他写入，请重新读取。")
        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        store.log(tid, "write", path=path, before=expected, after=digest(content), source=source)
        return digest(content)


def import_files(store, tid, paths):
    if not isinstance(paths, list) or not 1 <= len(paths) <= 30:
        raise ValueError("请一次选择 1 至 30 个文件。")
    room = store.room(tid)
    out = []
    for f in paths:
        src = Path(f)
        if not src.is_absolute() or src.is_symlink() or not src.is_file():
            raise ValueError("请选择常规文件。")
        dest = local_name("资料/" + src.name)
        size = src.stat().st_size
        if size > 256 * 1024 * 1024:
            raise ValueError("单文件超过 256 MB。可通过 AIScope 的“打开”只读查看，无需导入。")
        with parent_fd(room, dest, True) as (fd, name):
            srcfd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(srcfd, "rb") as r:
                if not stat.S_ISREG(os.fstat(r.fileno()).st_mode):
                    raise ValueError("文件类型不受支持。")
                tmp = ".import-" + uid()
                with os.fdopen(
                    os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd), "wb"
                ) as w:
                    while block := r.read(1024 * 1024):
                        if w.tell() + len(block) > 256 * 1024 * 1024:
                            raise ValueError("文件过大。")
                        w.write(block)
                    w.flush()
                    os.fsync(w.fileno())
            for n in range(10000):
                target = name if n == 0 else f"{src.stem} ({n}){src.suffix}"
                try:
                    os.link(tmp, target, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                except FileExistsError:
                    continue
                os.unlink(tmp, dir_fd=fd)
                dest = "资料/" + target
                break
            else:
                raise ValueError("重复文件过多。")
        store.log(tid, "attach", path=dest, size=size)
        out.append(dict(path=dest, size=size))
    return out


def preview_text(emit):
    """Hide the action envelope in a live preview, including split delimiters.

    Final validation still processes the unmodified response. Buffer only a
    potential marker at line start, never a whole file or private memo.
    """
    markers = ("~~~ailab", "\x60\x60\x60ailab")
    pending = ""
    hidden = False
    beginning = True

    def feed(chunk):
        nonlocal pending, hidden, beginning
        if hidden or not chunk:
            return
        value = pending + chunk
        pending = ""
        out = []
        for piece in value.splitlines(keepends=True):
            if beginning:
                if piece.startswith(markers):
                    hidden = True
                    break
                if any(marker.startswith(piece) for marker in markers):
                    pending = piece
                    break
            out.append(piece)
            beginning = piece.endswith(("\r", "\n"))
        if out:
            emit("".join(out))

    return feed


def extract(text):
    """Only an explicit final fenced block may propose an action."""
    match = re.search(r"(?ms)^(~~~|\x60{3})ailab[ \t]*\r?\n(.+?)\n\1\s*\Z", text)
    if not match:
        return text, []
    raw = json.loads(match[2])
    actions = raw if isinstance(raw, list) else [raw]
    if not actions:
        # Some clients emit a valid empty envelope even on a plain follow-up.
        return text[: match.start()].strip() or "[skip]", []
    if not 1 <= len(actions) <= 8 or not all(isinstance(x, dict) for x in actions):
        raise ValueError("动作列表必须包含 1 到 8 项。")
    return text[: match.start()].strip() or "已准备工作台修改。", actions


def public_fallback(text):
    # A damaged outer fence must not turn a memo action into a public message.
    if re.search(r'(?i)(?:^|[\s{,])["\x27]?op["\x27]?\s*:\s*["\x27]?memo\b', text):
        return "成员备忘格式不完整，未共享或保存。"
    return text.strip()


def prepare(store, tid, op, attached, trace=None, frozen_at=None, *, owner=None, scope=None):
    """Capture revision and compare-and-swap guards before proposing edits."""
    typ = op.get("op")
    fields = {
        "knowledge": {"category", "text", "sources"},
        "memo": {"text"},
        "rename": {"title"},
        "focus": {"text"},
        "task": {"title"},
        "branch": {"title"},
        "write": {"path", "text"},
        "state": {"task", "state", "summary"},
        "pin": {"id"},
    }
    if not isinstance(typ, str) or typ not in fields or op.keys() - fields[typ] - {"op"}:
        raise ValueError("动作或参数不受支持，请重新说明。")
    a = {"op": typ}
    delivered = set(trace["messages"]) | {trace["request"]} if trace is not None else None
    if typ == "memo":
        if not owner or not scope or not trace or "memory" not in trace:
            raise ValueError("备忘必须来自本课题的对应成员。")
        a.update(
            member=owner,
            text=clean(op["text"], 480),
            scope=scope,
            version=trace["memory"]["memoVersion"],
        )
    if typ in ("task", "branch", "rename"):
        a["title"] = clean(op.get("title"), 250 if typ == "task" else 96)
    if typ in ("rename", "focus"):
        field = "title" if typ == "rename" else "focus"
        a["before"] = store.topic(tid)[field]
    if typ == "focus":
        a["text"] = clean(op.get("text"), 4000)
    if typ == "knowledge":
        from .knowledge import TYPES

        if (
            op.get("category") not in TYPES
            or not isinstance(op.get("sources"), list)
            or len(op["sources"]) > 12
        ):
            raise ValueError("请提供条目类型与关联记录编号。")
        a.update(
            category=op["category"],
            text=clean(op["text"], 1500),
            sources=[int(x) for x in op["sources"]],
        )
        if a["category"] in ("evidence", "decision") and not a["sources"]:
            raise ValueError("证据和决定必须指向已有记录。请先引用原文。")
        for x in a["sources"]:
            if delivered is not None and x not in delivered:
                raise ValueError(f"本次没有提供 #{x}，请先引用原文。")
            store.visible(tid, x)
    if typ == "pin":
        a["id"] = int(op.get("id"))
        if delivered is not None and a["id"] not in delivered:
            raise ValueError("只能置顶本轮提供的原文，请先用 #编号 引用。")
        store.visible(tid, a["id"])
    if typ == "state":
        a.update(
            task=int(str(op.get("task", "")).lstrip("T")),
            state=op.get("state"),
            summary=str(op.get("summary", ""))[:1000],
        )
        task = store.one("SELECT * FROM tasks WHERE topic=? AND id=?", tid, a["task"])
        if not task or a["state"] not in (
            "open",
            "doing",
            "review",
            "paused",
            "done",
            "asking",
            "rejected",
        ):
            raise ValueError("任务不属于此课题或状态无效。")
        if trace is not None and a["task"] not in trace["tasks"]:
            raise ValueError("只能更新本轮提供的任务，请用 T编号 明确指定。")
        if frozen_at is not None and task["ts"] > frozen_at:
            raise ValueError("生成回复时该任务已变化，请重新核对。")
        a["revision"] = task["ts"]
    if typ == "write":
        path = local_name(op.get("path"))
        text = op.get("text")
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.encode()) > MAX_TEXT
            or "\x00" in text
        ):
            raise ValueError("写入的文本为空或过长。")
        old = read_text(store.room(tid), path)
        if (path in attached or old is not None) and attached.get(path) != digest(old):
            raise ValueError(f"请先在「文件」里把 {path} 加入本轮，以核对您要修改的版本。")
        a.update(path=path, text=text, expected=digest(old))
    return a


def queue(store, tid, mid, action):
    key = uid()
    store.run(
        "INSERT INTO approvals(id,topic,mid,action,status,ts) VALUES(?,?,?,?,'pending',?)",
        key,
        tid,
        mid,
        encode(action),
        time.time(),
    )
    return key


def detail(store, tid, key):
    row = store.one("SELECT * FROM approvals WHERE topic=? AND id=?", tid, key)
    if not row:
        raise ValueError("此操作不存在。")
    a = json.loads(row.pop("action"))
    if a["op"] == "memo" and row["status"] == "pending":
        from .memory import memo

        note = memo(store, tid, a["member"])
        row.update(
            before=note["body"],
            conflict=(a["version"] != note["version"] or a["scope"] != note["scope"]),
        )
    if a["op"] == "write":
        # If another editor replaced the destination with an unreadable file,
        # keep the rejection path open and never show the new contents.
        try:
            row["before"] = read_text(store.room(tid), a["path"])
            row["conflict"] = digest(row["before"]) != a["expected"]
        except (OSError, ValueError):
            row.update(before=None, conflict=True)
    row["action"] = a
    return row


def decide(store, tid, key, accept):
    with store.tx():
        row = detail(store, tid, key)
        if row["status"] != "pending":
            raise ValueError("该项已处理。")
        a = row["action"]
        typ = a["op"]
        result = "已拒绝"
        if accept:
            if row.get("conflict"):
                raise ValueError(
                    "备忘或课题范围已变化，请重新提出。"
                    if typ == "memo"
                    else "文件已经变化或不可读取，请重新提出。"
                )
            if typ in ("rename", "focus"):
                info = store.topic(tid)
                field = "title" if typ == "rename" else "focus"
                unchanged = (
                    (info[field] == a["before"])
                    if "before" in a
                    else (info["revision"] == a["revision"])
                )
                if not unchanged:
                    raise ValueError("课题已经变动，请核对后重新提出。")
            if typ == "rename":
                store.edit(tid, title=a["title"])
                result = "更名为「" + a["title"] + "」"
            elif typ == "focus":
                store.edit(tid, focus=a["text"])
                result = "更新了课题说明"
            elif typ == "branch":
                store.split(tid, [row["mid"]], a["title"])
                result = "创建子课题「" + a["title"] + "」"
            elif typ == "task":
                n = store.add_task(tid, a["title"], row["mid"])
                result = f"新建任务 T{n} · " + a["title"]
            elif typ == "memo":
                from .memory import set_memo

                set_memo(store, tid, a["member"], a["text"], a["version"], a["scope"])
                result = "已更新成员备忘"
            elif typ == "knowledge":
                from .knowledge import add

                n = add(store, tid, a["category"], a["text"], a["sources"] or [row["mid"]])
                result = f"记入课题状态 K{n}"
            elif typ == "pin":
                store.pin(tid, a["id"], True)
                result = f"置顶 #{a['id']}"
            elif typ == "state":
                task = store.one("SELECT * FROM tasks WHERE id=? AND topic=?", a["task"], tid)
                if not task or task["ts"] != a["revision"]:
                    raise ValueError("此任务已更新。")
                store.task_state(tid, a["task"], a["state"], a["summary"])
                result = f"更新了任务 T{a['task']}"
            elif typ == "write":
                write_text(store, tid, a["path"], a["text"], a["expected"], "ai:" + key)
                result = "写入 " + a["path"]
            else:
                raise ValueError("不支持的操作")
        store.run(
            "UPDATE approvals SET status=?,result=?,ts=? WHERE id=?",
            "done" if accept else "refused",
            result,
            time.time(),
            key,
        )
        # Resolved proposals do not become an alternate archive of private notes.
        if typ == "memo":
            store.run(
                "UPDATE approvals SET action=? WHERE id=?",
                encode(
                    {
                        "op": "memo",
                        "member": a["member"],
                        "text": "",
                        "version": a["version"],
                        "scope": a["scope"],
                    }
                ),
                key,
            )
        store.log(tid, "decision", key=key, accept=accept, op=typ)
        return result
