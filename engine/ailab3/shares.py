"""Anonymous, read-only access to a narrow set of public conversation URLs."""

from __future__ import annotations
from html.parser import HTMLParser
import json
import re
import subprocess
from urllib.parse import urlsplit
from .readers import run_reader
from .transcripts import Entry, Source, conversation, heading, plain

PROVIDERS = {
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
    "claude.ai": "Claude",
    "gemini.google.com": "Gemini",
    "g.co": "Gemini",
    "chat.deepseek.com": "DeepSeek",
}
FALLBACK = "请粘贴对话正文，或只保留链接。"


def reference(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", raw):
        raise ValueError("请输入完整的 HTTPS 链接。")
    p = urlsplit(raw)
    if p.scheme != "https" or not p.hostname or p.username is not None or p.port not in (None, 443):
        raise ValueError("仅接受不含登录信息的 HTTPS 链接。")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", p.netloc.removesuffix(":443")) or not p.netloc.isascii():
        raise ValueError("无法识别链接中的域名。")
    # Strip tracking, access tokens and fragments from provenance and requests.
    return "https://" + p.hostname + p.path


def fetch(link):
    url = reference(link)
    p = urlsplit(url)
    vendor = PROVIDERS.get(p.hostname)
    prefix = "/gemini/share/" if p.hostname == "g.co" else "/share/"
    if not vendor or not re.fullmatch(prefix + r"[A-Za-z0-9_-]{4,160}/?", p.path):
        raise ValueError("这个网址不属于可直接读取的公开分享页。" + FALLBACK)
    try:
        child = run_reader("share", url.encode("utf-8"))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("分享页未能及时载入。" + FALLBACK) from exc
    if child.returncode == 9:
        raise ValueError("分享内容过长，请使用对话导出文件。")
    if child.returncode:
        raise ValueError("未识别到公开对话，可能需要登录、分享已失效或页面无法读取。" + FALLBACK)
    data = json.loads(child.stdout)
    result = conversation(data, vendor)
    if not result:
        raise ValueError("没有读到可识别的对话正文。" + FALLBACK)
    if result.title.strip().casefold() == vendor.casefold():
        result.title = heading(result.entries[0].body.splitlines()[0])[:56]
    result.name = vendor + " 分享页"
    result.url = url
    result.note = "仅保存页面中识别到的文字。请核对首尾发言和数量，较长的对话建议用导出文件。"
    return result


class Page(HTMLParser):
    """Only visible text nodes; never render foreign HTML in the application."""

    void = set("area base br col embed hr img input link meta param source track wbr".split())
    skip = set(
        "script style template noscript svg nav aside form button iframe object audio video".split()
    )
    block = set("article section div p tr h1 h2 h3 h4 h5 h6 pre li blockquote".split())

    def __init__(self, vendor):
        super().__init__()
        self.vendor = vendor
        self.stack = []
        self.title, self.text, self.turns = [], [], []
        self.hidden, self.in_title, self.active, self.pre = 0, False, None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.void:
            if tag == "br" and not self.hidden:
                self.add("\n")
            return
        if len(self.stack) > 300:
            raise ValueError("网页嵌套过深。")
        skip = tag in self.skip or "hidden" in a or a.get("aria-hidden") == "true"
        self.hidden += int(skip)
        if tag == "title":
            self.in_title = True
        role = a.get("data-message-role") or a.get("data-message-author-role") or a.get("data-role")
        key = a.get("data-testid")
        if tag == "user-query" or key in ("user-message", "user-query"):
            role = "user"
        if (
            tag == "model-response"
            or key in ("assistant-message", "model-response")
            or ("font-claude-response" in (a.get("class") or "").split())
        ):
            role = "assistant"
        start = not self.hidden and self.active is None and role in ("user", "assistant", "model")
        if start:
            self.active = ("我" if role == "user" else self.vendor, [])
        if tag == "pre":
            self.pre += 1
        self.stack.append((tag, skip, start))
        if tag in self.block and not self.hidden:
            self.add("\n")

    def handle_endtag(self, tag):
        if tag in self.void or not any(x[0] == tag for x in reversed(self.stack)):
            return
        while self.stack:
            name, skip, start = self.stack.pop()
            if name == "title":
                self.in_title = False
            if name == "pre":
                self.pre -= 1
            if name in self.block and not self.hidden:
                self.add("\n")
            if start:
                author, body = self.active
                txt = "".join(body).strip()
                if txt:
                    self.turns.append(Entry(author, txt))
                self.active = None
            self.hidden -= int(skip)
            if name == tag:
                return

    def add(self, value):
        dest = self.active[1] if self.active else self.text
        if value == "\n" and (not dest or dest[-1] == "\n"):
            return
        dest.append(value)

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        elif not self.hidden:
            self.add(data if self.pre else re.sub(r"[ \t\r\n]+", " ", data))


def saved_page(raw):
    page = Page("AI")
    page.feed(raw)
    page.close()
    title = heading("".join(page.title), "")
    if page.turns:
        return Source(title or heading(page.turns[0].body)[:56], "对话", page.turns)
    return plain("".join(page.text), title)
