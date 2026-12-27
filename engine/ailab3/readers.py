"""One-shot decoders. Only bytes from the explicit source enter their stdin."""

from pathlib import Path
import subprocess
import sys
import os
import tempfile
import json
from . import host

SCRIPTS = {"pdf": "pdf_text.swift", "share": "share_reader.swift"}


def run_reader(kind, data):
    if host.WINDOWS:
        return windows_reader(kind, data)
    name = "ailab3-" + kind
    if getattr(sys, "frozen", False):
        command = [str(Path(sys.executable).parent / name)]
    else:
        script = Path(__file__).resolve().parents[1] / SCRIPTS[kind]
        reader = script.parent.parent / ".local" / name
        if reader.is_file() and reader.stat().st_mtime_ns >= script.stat().st_mtime_ns:
            command = [str(reader)]
        else:
            command = ["/usr/bin/swift", str(script)]
    with tempfile.TemporaryDirectory(prefix="ailab3-reader-") as tmp:
        # Never pass the engine's API credentials, other environment settings or workspace path.
        env = {
            "TMPDIR": tmp,
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": os.environ.get("HOME", tmp),
            "LANG": "en_US.UTF-8",
        }
        return subprocess.run(command, input=data, capture_output=True, timeout=28, env=env, cwd=tmp)


def windows_reader(kind, data):
    entry = Path(__file__).resolve().parents[1] / ("entry" + Path(__file__).suffix)
    if kind not in SCRIPTS:
        raise ValueError("未知的导入格式。")
    args = [sys.executable, "-B", "-X", "utf8", str(entry), "--read-" + kind]
    with tempfile.TemporaryDirectory(prefix="ailab3-reader-") as tmp:
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        env.update(TEMP=tmp, TMP=tmp, USERPROFILE=tmp)
        return subprocess.run(
            args, input=data, capture_output=True, timeout=28, env=env, cwd=tmp,
            creationflags=host.NO_WINDOW,
        )


def pdf_pages(raw):
    from io import BytesIO
    from pypdf import PdfReader

    doc = PdfReader(BytesIO(raw))
    if doc.is_encrypted:
        raise ValueError("文档已加密。")
    if len(doc.pages) > 600:
        raise OverflowError
    pages, size = [], 0
    for page in doc.pages:
        text = page.extract_text() or ""
        size += len(text.encode("utf-8"))
        if size > 12_000_000:
            raise OverflowError
        pages.append(text)
    return pages


def static_share(url):
    """No browser profile, JavaScript, redirects, fallback credentials or secondary resources."""
    import http.client
    import re
    from urllib.parse import urlsplit
    from .shares import Page, PROVIDERS, reference

    dest = urlsplit(reference(url))
    vendor = PROVIDERS.get(dest.hostname)
    prefix = "/gemini/share/" if dest.hostname == "g.co" else "/share/"
    if not vendor or not re.fullmatch(prefix + r"[A-Za-z0-9_-]{4,160}/?", dest.path):
        raise ValueError
    conn = http.client.HTTPSConnection(dest.hostname, timeout=15)
    try:
        conn.request("GET", dest.path, headers={"Accept": "text/html", "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise ValueError
        html = response.read(8_000_001)
        if len(html) > 8_000_000:
            raise OverflowError
    finally:
        conn.close()
    page = Page(vendor)
    page.feed(html.decode("utf-8"))
    page.close()
    if not page.turns:
        raise ValueError
    if len(page.turns) > 20_000 or sum(len(r.body) for r in page.turns) > 4_000_000:
        raise OverflowError
    return {"title": "".join(page.title), "messages": [
        {"role": "user" if r.author == "我" else "assistant", "content": r.body}
        for r in page.turns
    ]}


def reader_child(kind):
    try:
        if kind == "pdf":
            data = sys.stdin.buffer.read(64_000_001)
            if len(data) > 64_000_000:
                return 3
            result = pdf_pages(data)
        else:
            result = static_share(sys.stdin.buffer.read(2049).decode("utf-8"))
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    except OverflowError:
        return 3 if kind == "pdf" else 9
    except Exception:
        return 2
    return 0
