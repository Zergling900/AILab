"""Read explicit local sources. A folder listing never reads the files it lists."""

from __future__ import annotations
from contextlib import contextmanager
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile
from . import shares
from .readers import run_reader
from .transcripts import (
    CHAT_KEYS,
    MAX_ROWS,
    MAX_TEXT,
    Source,
    as_entry,
    conversation,
    document_parts,
    heading,
    plain,
    variants,
)

TEXT = {".md", ".markdown", ".txt", ".tex", ".rst", ".csv", ".tsv"}
FORMATS = TEXT | {".pdf", ".docx", ".json", ".jsonl", ".zip", ".html", ".htm"}
MAX_EXPORT = 256_000_000
MAX_CHOICES = 10_000


def codex_file(link):
    """Match just the supplied UUIDv7 in its possible local calendar dates. No profile crawl."""
    m = re.fullmatch(
        r"codex://threads/([a-f0-9]{8}-[a-f0-9]{4}-7[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12})/?",
        link,
        re.I,
    )
    if not m:
        raise ValueError("请粘贴完整的本机 Codex 对话链接，或直接选择对应的 JSONL 文件。")
    thread = m.group(1).lower()
    stamp = int(thread.replace("-", "")[:12], 16)
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    try:
        date = datetime.datetime.fromtimestamp(stamp / 1000, datetime.timezone.utc).date()
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("本机对话链接中的时间无效。") from exc
    if root.is_absolute() and not root.is_symlink():
        for off in (0, -1, 1):
            folder = root / (date + datetime.timedelta(days=off)).strftime("%Y/%m/%d")
            if any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent)):
                continue
            for f in folder.glob("rollout-????-??-??T??-??-??-" + thread + ".jsonl"):
                with opened(f) as reader:
                    try:
                        header = json.loads(reader.readline(1_000_000))
                    except (ValueError, RecursionError):
                        continue
                if (
                    isinstance(header, dict)
                    and header.get("type") == "session_meta"
                    and isinstance(header.get("payload"), dict)
                    and header["payload"].get("id") == thread
                ):
                    return f
    raise ValueError("本机找不到对应的 Codex 对话。可选择 JSONL 文件，或从原对话中复制文字。")


def folder(path):
    choices = []
    with os.scandir(path) as files:
        for f in files:
            if (
                not f.name.startswith(".")
                and Path(f.name).suffix.lower() in FORMATS
                and f.is_file(follow_symlinks=False)
            ):
                choices.append(f.name)
                if len(choices) > 500:
                    raise ValueError("文件夹中的资料超过 500 个，请直接选择所需文件。")
    if not choices:
        raise ValueError("这个文件夹中没有可导入的文档或对话。请选取具体文件或旧课题目录。")
    return [{"key": x, "title": x} for x in sorted(choices, key=str.casefold)]


def check(path):
    if (
        not path.is_absolute()
        or path.is_symlink()
        or not path.is_file()
        or path.suffix.lower() not in FORMATS
        or path.name.startswith(".")
    ):
        raise ValueError("请选取本机的文档或对话导出文件。")
    limit = {
        ".zip": 512_000_000,
        ".json": MAX_EXPORT,
        ".jsonl": MAX_EXPORT,
        ".pdf": 64_000_000,
        ".docx": 32_000_000,
    }.get(path.suffix.lower(), 16_000_000)
    n = path.stat().st_size
    if not 0 < n <= limit:
        raise ValueError(f"「{path.name}」为空或超过 {limit // 1_000_000} MB。")
    return n


@contextmanager
def opened(path):
    check(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("请选择普通文件。")
        yield stream


def digest(path):
    with opened(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pdf(raw, title):
    try:
        p = run_reader("pdf", raw)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("PDF 读取工具不可用或已超时，请改用文字版。") from exc
    if p.returncode == 3:
        raise ValueError("PDF 超过 600 页或文字量过大，请分章节导入。")
    if p.returncode:
        raise ValueError("无法打开 PDF，请检查文件是否损坏或已加密。")
    pages = json.loads(p.stdout)
    rows = [r for i, s in enumerate(pages, 1) for r in document_parts(s, f"第 {i} 页")]
    if not rows:
        raise ValueError("该 PDF 没有可提取文字，扫描件请先做 OCR。")
    skipped = sum(not x.strip() for x in pages)
    note = f"共 {len(pages)} 页，提取文字并保留页码。未读取图片、公式版式和批注。"
    if skipped:
        note += f"其中 {skipped} 页未识别到文字。"
    return Source(title, "PDF", rows, note=note)


def docx(stream, title):
    with ZipFile(stream) as book:
        info = book.getinfo("word/document.xml")
        if info.file_size > 16_000_000 or info.flag_bits & 1:
            raise ValueError("Word 正文太大或已加密。")
        data = book.read(info)
    if b"<!" in data or b"\0" in data:
        raise ValueError("Word 文档结构不支持。")
    root = ET.fromstring(data)
    paragraphs = []
    for para in root.iterfind(".//{*}p"):
        chunks = []
        for x in para.iter():
            tag = x.tag.rsplit("}", 1)[-1]
            if tag == "t":
                chunks.append(x.text or "")
            elif tag in ("tab", "br", "cr"):
                chunks.append("\t" if tag == "tab" else "\n")
        if chunks:
            paragraphs.append("".join(chunks))
    result = plain("\n".join(paragraphs), title, detect=False)
    result.format = "Word"
    result.note = "只提取文档正文，未复制图像、批注和版式。"
    return result


def json_values(reader):
    """Iterate a large top-level array, keeping only one raw conversation in memory."""
    decoder = json.JSONDecoder()
    buf, index, eof = "", 0, False

    def more(n=131_072):
        nonlocal buf, index, eof
        block = reader.read(n)
        eof = not block
        buf = buf[index:] + block
        index = 0

    def peek():
        nonlocal index
        while True:
            while index < len(buf) and buf[index].isspace():
                index += 1
            if index < len(buf):
                return buf[index]
            if eof:
                return ""
            more()

    if peek() != "[":
        raw = buf[index:] + reader.read(16_000_001)
        if len(raw) > 16_000_000:
            raise ValueError("单段 JSON 过大，请分开导出。")
        obj = json.loads(raw)
        if isinstance(obj, dict) and isinstance(obj.get("conversations"), list):
            yield from obj["conversations"]
        else:
            yield obj
        return
    index += 1
    first = True
    while peek() != "]":
        if not first:
            if peek() != ",":
                raise ValueError("JSON 列表格式有误。")
            index += 1
            peek()
        first = False
        while True:
            try:
                value, end = decoder.raw_decode(buf, index)
            except json.JSONDecodeError:
                if eof or len(buf) - index > 16_000_000:
                    raise ValueError("JSON 格式有误或单段对话过大。") from None
            else:
                if end < len(buf) or eof:
                    index = end
                    yield value
                    del value
                    break
            more(max(131_072, min(len(buf) - index, 2_000_000)))
    index += 1
    if peek():
        raise ValueError("JSON 列表结尾异常。")


def values(stream, ext):
    if ext == ".zip":
        # Only read conversation JSON entries in memory. Never extract files or follow archive paths.
        with ZipFile(stream) as book:
            parts = [
                f
                for f in book.infolist()
                if re.fullmatch(r"(?:[^/\\]+/)*conversations(?:[-_]\d+)?\.json", f.filename, re.I)
                and ".." not in f.filename.split("/")
            ]
            if not parts or len(parts) > 128 or sum(f.file_size for f in parts) > MAX_EXPORT:
                raise ValueError(
                    "请选含 conversations.json 或分卷对话 JSON 的导出包，正文合计不超过 256 MB。"
                )
            for part in sorted(parts, key=lambda f: f.filename):
                if part.flag_bits & 1:
                    raise ValueError("无法打开加密的导出包。")
                with book.open(part) as src, io.TextIOWrapper(src, encoding="utf-8-sig") as reader:
                    yield from json_values(reader)
    else:
        with io.TextIOWrapper(stream, encoding="utf-8-sig") as reader:
            if ext == ".jsonl":
                for line in reader:
                    if len(line) > 16_000_000:
                        raise ValueError("单条导出记录过大。")
                    if line.strip():
                        yield json.loads(line)
            else:
                yield from json_values(reader)


def export(stream, ext, stem, choice):
    choices, rows, candidate = [], [], None
    missed, chars, conversations = 0, 0, 0
    events = []
    event_chars = 0
    for obj in values(stream, ext):
        if isinstance(obj, dict) and any(k in obj for k in CHAT_KEYS):
            for variant in variants(obj):
                conversations += 1
                key = str(conversations)
                if choice and key != choice:
                    continue
                section = conversation(variant)
                if not section:
                    missed += 1
                    continue
                choices.append({"key": key, "title": section.title, "count": len(section.entries)})
                if len(choices) > MAX_CHOICES:
                    raise ValueError("对话超过一万段，请按分卷导入。")
                if key == choice or (not choice and len(choices) == 1):
                    candidate = section
            continue
        if ext == ".jsonl" and isinstance(obj, dict) and obj.get("type") == "event_msg":
            data = obj.get("payload")
            if (
                isinstance(data, dict)
                and data.get("type") in ("user_message", "agent_message")
                and data.get("phase") not in ("commentary", "analysis")
            ):
                role = "user" if data["type"] == "user_message" else "assistant"
                entry = as_entry(
                    {"role": role, "content": data.get("message"), "timestamp": obj.get("timestamp")},
                    "Codex",
                )
                if entry:
                    events.append(entry)
                    event_chars += len(entry.body)
                    if event_chars > MAX_TEXT or len(events) > MAX_ROWS:
                        raise ValueError("对话过长，请分段导入。")
            continue
        row = as_entry(obj)
        if row:
            chars += len(row.body)
            if chars > MAX_TEXT or len(rows) >= MAX_ROWS:
                raise ValueError("对话太长，请分段导入。")
            rows.append(row)
    # Full Codex logs duplicate both sides as response_item and event_msg.
    # Use the visible event stream only if it includes all recorded speakers.
    if events and {r.author for r in rows} <= {r.author for r in events}:
        rows = events
    if choices and rows:
        raise ValueError("包含混合对话格式，请分开导入。")
    if choice and not candidate:
        raise ValueError("找不到所选对话，请重新选择导出文件。")
    if len(choices) > 1 and not choice:
        return choices
    if not candidate and rows:
        candidate = Source(heading(stem), "对话", rows)
    if not candidate:
        raise ValueError("没有识别到可见的用户或 AI 发言。请选对话导出文件，或粘贴正文。")
    candidate.note = "只保留可识别的文字发言。只取当前或选中的分支，不带入工具调用和原会话权限。"
    if missed:
        candidate.note += f"有 {missed} 段没有可读取的正文。"
    return candidate


def read(path, choice=None):
    ext = path.suffix.lower()
    try:
        with opened(path) as stream:
            title = heading(path.stem)
            if ext in (".json", ".jsonl", ".zip"):
                result = export(stream, ext, title, choice)
            elif ext == ".docx":
                result = docx(stream, title)
            elif ext == ".pdf":
                result = pdf(stream.read(), title)
            else:
                raw = stream.read()
                text = raw.decode(
                    "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
                )
                if ext in (".html", ".htm"):
                    result = shares.saved_page(text)
                else:
                    result = plain(text, title, detect=ext in (".md", ".markdown", ".txt"))
    except UnicodeError as e:
        raise ValueError(f"无法读取「{path.name}」的编码，请转成 UTF-8。") from e
    except (
        BadZipFile,
        KeyError,
        ET.ParseError,
        json.JSONDecodeError,
        RecursionError,
        RuntimeError,
        EOFError,
    ) as e:
        raise ValueError(f"「{path.name}」不完整或格式不符，请检查导出文件。") from e
    if isinstance(result, Source):
        result.name = path.name
    return result
