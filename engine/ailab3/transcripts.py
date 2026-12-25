"""Normalize visible turns, never tool calls, private reasoning or executable instructions."""

from __future__ import annotations
import datetime
import json
import re
from dataclasses import dataclass

MAX_TEXT = 8_000_000
MAX_ROWS = 20_000


@dataclass(frozen=True)
class Entry:
    author: str
    body: str
    timestamp: float | None = None
    location: str = ""


@dataclass
class Source:
    title: str
    format: str
    entries: list[Entry]
    name: str = ""
    url: str = ""
    note: str = ""


def heading(value, default="导入的课题"):
    if not isinstance(value, str) or not value.strip():
        return default
    summary = " ".join(value.split()).strip("# *\t")
    return summary[:96].strip() or default


def timestamp(x):
    try:
        if isinstance(x, str):
            dt = datetime.datetime.fromisoformat(x.replace("Z", "+00:00"))
            x = dt.timestamp() if dt.tzinfo else None
        if type(x) in (int, float):
            seconds = x / 1000 if x > 10**12 else x
            if 0 < seconds < 4102444800:
                return seconds
    except (ValueError, OverflowError, OSError):
        pass
    return None


def blocks(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get("content_type") not in (None, "text", "multimodal_text", "code"):
            return ""
        value = value.get("parts", [value])
    if not isinstance(value, list):
        return ""
    texts = []
    for part in value:
        if isinstance(part, str):
            texts.append(part)
        elif (
            isinstance(part, dict)
            and not part.get("thought")
            and part.get("type") in (None, "text", "input_text", "output_text")
            and part.get("content_type") in (None, "text")
            and isinstance(part.get("text"), str)
        ):
            texts.append(part["text"])
    return "\n".join(texts)


def as_entry(item, assistant="AI"):
    if not isinstance(item, dict):
        return None
    # Codex CLI logs include events twice. Only visible response_item messages count.
    if item.get("type") == "response_item":
        payload = item.get("payload")
        if (
            not isinstance(payload, dict)
            or payload.get("type") != "message"
            or payload.get("phase") in ("analysis", "commentary")
        ):
            return None
        item = {**payload, "timestamp": item.get("timestamp")}
        assistant = "Codex"
    if isinstance(item.get("message"), dict):
        item = {**item["message"], "timestamp": item.get("timestamp", item["message"].get("timestamp"))}
    if isinstance(item.get("fragments"), list):
        # Only displayed request/response fragments, never search or reasoning fragments.
        visible = [
            f
            for f in item["fragments"]
            if isinstance(f, dict)
            and f.get("type") in ("REQUEST", "RESPONSE")
            and isinstance(f.get("content"), str)
        ]
        if not visible or len({f["type"] for f in visible}) != 1:
            return None
        item = {
            **item,
            "role": "user" if visible[0]["type"] == "REQUEST" else "assistant",
            "content": "\n".join(f["content"] for f in visible),
            "timestamp": item.get("inserted_at"),
        }
        assistant = "DeepSeek"
    author, meta = item.get("author"), item.get("metadata")
    role = item.get("role") or item.get("sender")
    if isinstance(author, dict):
        role = author.get("role", role)
    if role not in ("human", "user", "assistant", "model", "ai"):
        return None
    if (isinstance(meta, dict) and meta.get("is_visually_hidden_from_conversation")) or item.get(
        "hidden"
    ):
        return None
    if item.get("recipient") not in (None, "all") or item.get("channel") in ("analysis", "tool"):
        return None
    text = blocks(item.get("content", item.get("parts"))) or blocks(item.get("text"))
    if not text.strip() or text.lstrip().startswith(
        (
            "<environment_context>",
            "<permissions instructions>",
            "<heartbeat>",
            "<turn_aborted>",
            "<local-command-caveat>",
        )
    ):
        return None
    if text.lstrip().startswith("# AGENTS.md instructions") and "<INSTRUCTIONS>" in text:
        return None
    who = "我" if role in ("human", "user") else ("Gemini" if role == "model" else assistant)
    ts = timestamp(item.get("create_time") or item.get("created_at") or item.get("timestamp"))
    return Entry(who, text.strip(), ts)


def tree(obj):
    nodes, key = obj["mapping"], obj.get("current_node")
    if isinstance(nodes, list):
        nodes = {x.get("id"): x for x in nodes if isinstance(x, dict) and isinstance(x.get("id"), str)}
    if not isinstance(nodes, dict):
        raise ValueError("对话分支结构无法读取。")
    if key:
        return nodes, [key]
    parents = {
        n.get("parent")
        for n in nodes.values()
        if isinstance(n, dict) and isinstance(n.get("parent"), str)
    }
    return nodes, [k for k in nodes if k not in parents]


def variants(obj):
    if "mapping" not in obj or obj.get("current_node"):
        yield obj
        return
    nodes, leaves = tree(obj)
    if not leaves or len(leaves) > 128 or len(nodes) * len(leaves) > 500_000:
        raise ValueError("对话分支过多或结构损坏，请直接复制所需的对话。")
    for i, key in enumerate(leaves, 1):
        title = heading(obj.get("title") or obj.get("name"))
        if len(leaves) > 1:
            title = title[:82] + f" · 分支 {i}"
        yield {**obj, "title": title, "mapping": nodes, "current_node": key}


def branch(obj):
    nodes, leaves = tree(obj)
    if len(leaves) != 1:
        raise ValueError("分支不明确，请改用 JSON 文件选择需要的对话。")
    key = leaves[0]
    path, seen = [], set()
    while key is not None:
        if not isinstance(key, str) or key in seen or not isinstance(nodes.get(key), dict):
            raise ValueError("对话分支损坏，请重新导出或粘贴正文。")
        seen.add(key)
        node = nodes[key]
        path.append(node)
        key = node.get("parent")
    return reversed(path)


CHAT_KEYS = ("mapping", "linear_conversation", "chat_messages", "messages", "contents")


def conversation(obj, default="AI"):
    title = ""
    if isinstance(obj, dict):
        title = obj.get("title") or obj.get("name")
        if "mapping" in obj:
            items, default = branch(obj), "ChatGPT"
        elif "linear_conversation" in obj:
            items, default = obj["linear_conversation"], "ChatGPT"
        elif "chat_messages" in obj:
            items, default = obj["chat_messages"], "Claude"
        elif "contents" in obj:
            items, default = obj["contents"], "Gemini"
        else:
            items = obj.get("messages") or [obj]
        if "mapping" not in obj and not isinstance(items, list):
            return None
    elif isinstance(obj, list):
        items = obj
    else:
        return None
    rows = [entry for x in items if (entry := as_entry(x, default))]
    if not rows:
        return None
    return Source(heading(title, heading(rows[0].body.splitlines()[0])[:56]), "对话", rows)


SPEAKERS = re.compile(
    r"^[ \t]*(?:#{1,5}\s+)?(?:\*\*)?(我|你|您|用户|人类|user|you|human|助手|assistant|AI|模型|ChatGPT|GPT|Claude|Gemini|DeepSeek|Codex|Copilot|Grok)"
    r"(?:\s*(?:说|答|回复|提问|回答|said))?(?:\*\*)?\s*[:：](?:\*\*)?\s*(.*)$",
    re.I,
)
NAMES = {
    x.lower(): x
    for x in ("AI", "ChatGPT", "GPT", "Claude", "Gemini", "DeepSeek", "Codex", "Copilot", "Grok")
}


def dialogue(text):
    turns = []
    name, lines, fence = "", [], ""
    for line in text.splitlines():
        marker = line.lstrip()[:3]
        if marker in ("```", "~~~"):
            fence = "" if marker == fence else fence or marker
        m = SPEAKERS.match(line) if not fence else None
        if not m:
            lines.append(line)
            continue
        chunk = "\n".join(lines).strip()
        if chunk:
            turns.append(Entry(name or "资料", chunk))
        label, rest = m.groups()
        label = label.lower()
        name = (
            "我"
            if label in ("我", "你", "您", "用户", "人类", "user", "you", "human")
            else NAMES.get(label, "AI")
        )
        lines = [rest]
    chunk = "\n".join(lines).strip()
    if name and chunk:
        turns.append(Entry(name, chunk))
    speakers = {e.author for e in turns} - {"资料"}
    return turns if len(speakers) > 1 else []


def document_parts(text, location=""):
    # Leave room for surrounding context when a user quotes a single section.
    result = []
    start = 0
    while start < len(text):
        end = min(len(text), start + 12_000)
        if end < len(text):
            cut = text.rfind("\n", start + 6_000, end)
            if cut != -1:
                end = cut + 1
        body = text[start:end].strip()
        if body:
            part = f"第 {len(result) + 1} 段" if len(text) > 12_000 else ""
            result.append(Entry("资料", body, location=" · ".join(x for x in (location, part) if x)))
        start = end
    return result


def plain(text, title="", *, detect=True):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ValueError("没有可读取的正文。")
    if len(text) > MAX_TEXT:
        raise ValueError("文字太多，请按章节分开导入。")
    text = text.strip()
    rows = dialogue(text) if detect else []
    lead = rows[0].body if rows else text
    first = heading(lead.split("\n", 1)[0])[:56]
    return Source(heading(title, first), "对话" if rows else "文档", rows or document_parts(text))


def pasted(text):
    if isinstance(text, str) and text.lstrip().startswith(("{", "[")):
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError):
            pass
        else:
            if isinstance(obj, list) and any(
                isinstance(c, dict) and any(k in c for k in CHAT_KEYS) for c in obj
            ):
                raise ValueError("检测到对话合集。请将其保存为 JSON 文件后选择要导入的对话。")
            parsed = conversation(obj)
            if parsed:
                return parsed
            if isinstance(obj, dict) and any(k in obj for k in CHAT_KEYS):
                raise ValueError("未找到可见的对话正文。")
    return plain(text)
