"""A single, preview-first path into a new topic. No model sessions are involved."""

from __future__ import annotations
from . import host
from dataclasses import dataclass
import hashlib
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlsplit
from . import import_files, legacy, shares
from .store import clean, encode
from .transcripts import Entry, MAX_ROWS, MAX_TEXT, Source, heading, pasted


@dataclass
class Snapshot:
    sources: list[Source]
    files: dict[Path, str]
    fingerprint: str
    legacy_dir: Path | None = None


def signature(sources):
    h = hashlib.sha256()
    count, chars = 0, 0
    for source in sources:
        for row in source.entries:
            count += 1
            chars += len(row.body)
            if count > MAX_ROWS or chars > MAX_TEXT or len(row.body) > 2_000_000:
                raise ValueError("正文过多，请分开导入（最多 2 万条、800 万字，单条最多 200 万字）。")
            if "\x00" in row.body or not row.body.strip():
                raise ValueError("正文中包含无效文字。")
            # Title and filename may change without changing the substance.
            h.update(
                encode([row.author, row.body, source.url if source.format == "链接" else None]).encode()
            )
            h.update(b"\n")
    if not count:
        raise ValueError("没有可导入的正文。")
    return h.hexdigest()


def describe(source):
    rows = source.entries
    indexes = list(range(len(rows))) if len(rows) <= 4 else [0, 1, len(rows) - 2, len(rows) - 1]
    return {
        "title": source.title,
        "format": source.format,
        "name": source.name,
        "note": source.note,
        "url": source.url,
        "records": len(rows),
        "chars": sum(len(e.body) for e in rows),
        "sample": [
            {
                "index": i,
                "author": rows[i].author,
                "location": rows[i].location,
                "body": rows[i].body
                if len(rows[i].body) <= 320
                else rows[i].body[:210] + " … " + rows[i].body[-96:],
            }
            for i in indexes
        ],
    }


def written(p):
    text = p.get("text", "")
    if not isinstance(text, str) or len(text) > 450_000:
        raise ValueError("粘贴内容最多 45 万字，更多内容请使用文件。")
    url = shares.reference(p["url"]) if p.get("url") else ""
    if p.get("reference"):
        if not url or text.strip():
            raise ValueError("请确认只保存链接。")
        host = urlsplit(url).hostname
        return Source(
            host + " · 对话链接",
            "链接",
            [Entry("资料", "仅保留来源链接，未导入对话正文。")],
            host,
            url,
            "仅保留链接，不联网。链接可从导入记录打开。",
        )
    if url and not text.strip():
        return shares.fetch(url)
    item = pasted(text)
    item.name = "粘贴的对话" if item.format == "对话" else "粘贴的资料"
    item.url = url
    if url:
        item.note = "正文来自粘贴，未联网读取。链接仅作出处。"
    return item


class Intake:
    def __init__(self, db):
        self.db = db
        self.lock = threading.Lock()
        self.pending = {}

    def preview(self, p):
        with self.lock:
            try:
                return self._preview(p)
            except (OSError, UnicodeError) as exc:
                raise ValueError("无法读取来源，请检查文件是否可用、是否有权限及文字编码。") from exc

    def keep(self, item):
        token = secrets.token_urlsafe(18)
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        if len(self.pending) >= 2:
            self.pending.pop(next(iter(self.pending)))
        self.pending[token] = (now + 900, item)
        return token

    def discard(self, key):
        with self.lock:
            self.pending.pop(key, None)

    def existing(self, digest):
        row = self.db.one("SELECT topic FROM source_imports WHERE digest=?", digest)
        return row and row["topic"]

    def _preview(self, p):
        paths = p.get("paths")
        thread = p.get("thread")
        if isinstance(thread, str) and thread:
            paths = [str(import_files.codex_file(thread))]
        files = {}
        if paths is None:
            sources = [written(p)]
        else:
            if (
                not isinstance(paths, list)
                or not 1 <= len(paths) <= 20
                or any(not isinstance(x, str) for x in paths)
            ):
                raise ValueError("一次请选择 1 至 20 个文件。")
            paths = [Path(x) for x in paths]
            base = paths[0]
            if len(paths) == 1 and base.is_dir():
                if not base.is_absolute() or host.linked(base):
                    raise ValueError("请直接选择文件夹。")
                if (base / ".ailab2").exists() or host.linked(base / ".ailab2"):
                    old = legacy.scan(self.db, base)
                    preview = Snapshot([], {}, old["fingerprint"], base)
                    return {
                        "token": self.keep(preview),
                        "kind": "legacy",
                        "title": old["topics"][0]["title"],
                        "topics": old["topics"],
                        "existing": next((x["existing"] for x in old["topics"] if x["existing"]), None),
                    }
                options = import_files.folder(base)
                names = p.get("files")
                if names is None:
                    return {"kind": "files", "name": base.name, "options": options}
                allowed = {x["key"] for x in options}
                if (
                    not isinstance(names, list)
                    or not 1 <= len(names) <= 20
                    or any(not isinstance(x, str) or x not in allowed for x in names)
                ):
                    raise ValueError("请重新选择文件夹中的 1 至 20 个文件。")
                paths = [base / n for n in names]
            if len(set(paths)) != len(paths):
                raise ValueError("请勿重复选择同一文件。")
            if len(paths) > 1 and sum(import_files.check(f) for f in paths) > 64_000_000:
                raise ValueError("多个文件合计最多 64 MB。请单独打开较大的导出包。")
            sources, chars = [], 0
            for f in paths:
                before = import_files.digest(f)
                if p.get("choice") and (len(paths) != 1 or p.get("digest") != before):
                    raise ValueError("对话列表已变化，请重新选择文件。")
                result = import_files.read(f, p.get("choice"))
                if import_files.digest(f) != before:
                    raise ValueError("读取期间文件已变化，请重新预览。")
                if isinstance(result, list):
                    if len(paths) > 1:
                        raise ValueError(f"「{f.name}」包含多段对话，请单独选择此文件。")
                    return {"kind": "conversations", "name": f.name, "options": result, "digest": before}
                if thread:
                    result.title = heading(result.entries[0].body.splitlines()[0])[:56]
                    result.name = "本机 Codex 对话"
                    result.note = "本机对话的文字副本。若原对话继续更新，请重新预览。"
                chars += sum(len(e.body) for e in result.entries)
                if chars > MAX_TEXT:
                    raise ValueError("正文超过 800 万字，请分开导入。")
                sources.append(result)
                files[f] = before
        fingerprint = signature(sources)
        title = (
            sources[0].title
            if len(sources) == 1
            else (
                heading(base.name)
                if p.get("files")
                else heading(sources[0].title[:65] + f" 等 {len(sources)} 份资料")
            )
        )
        return {
            "kind": "content",
            "title": title,
            "sources": [describe(s) for s in sources],
            "existing": self.existing(fingerprint),
            "token": self.keep(Snapshot(sources, files, fingerprint)),
        }

    def commit(self, token, title):
        title = clean(title)
        with self.lock:
            expires, snapshot = self.pending.get(token, (0, None))
            if not snapshot or expires < time.monotonic():
                self.pending.pop(token, None)
                raise ValueError("预览已失效，请重新预览后再导入。")
            if snapshot.legacy_dir:
                result = legacy.import_legacy(self.db, snapshot.legacy_dir, snapshot.fingerprint, title)
                topic = result["id"]
            else:
                try:
                    if any(import_files.digest(path) != old for path, old in snapshot.files.items()):
                        raise ValueError
                except (OSError, ValueError) as exc:
                    raise ValueError("预览后源文件已变化或不可访问，请重新预览。") from exc
                topic = self._create(title, snapshot)
            self.pending.pop(token, None)
            return {"id": topic}

    def _create(self, title, snapshot):
        db = self.db
        with db.tx():
            if self.existing(snapshot.fingerprint):
                raise ValueError("已导入相同内容，未重复创建课题。")
            tid = db.new(title)
            db.run("INSERT INTO source_imports(digest,topic) VALUES(?,?)", snapshot.fingerprint, tid)
            for src in snapshot.sources:
                for n, row in enumerate(src.entries, 1):
                    trace = {
                        "name": src.name,
                        "format": src.format,
                        "location": row.location,
                        "index": n,
                        "url": src.url,
                        "originalTime": row.timestamp is not None,
                    }
                    if src.format == "对话":
                        trace["title"] = src.title
                    db.post(tid, row.author, "archive", row.body, {"imported": trace}, ts=row.timestamp)
            db.log(
                tid,
                "import",
                sources=len(snapshot.sources),
                records=sum(len(src.entries) for src in snapshot.sources),
            )
            return tid
