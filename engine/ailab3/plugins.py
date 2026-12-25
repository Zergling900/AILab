"""Versioned, declarative extensions. No eval, executable hooks, shell or network grants."""

import json
import re
from pathlib import Path
from .store import encode, clean


def check(obj):
    if (
        not isinstance(obj, dict)
        or obj.get("api") != 1
        or obj.keys() - {"api", "id", "name", "description", "entries", "version"}
    ):
        raise ValueError("插件需使用 AILab3 API 1。")
    ident = clean(obj.get("id"), 60)
    if not re.fullmatch(r"[a-z][a-z0-9.-]*", ident):
        raise ValueError("插件编号不合法。")
    clean(obj.get("name"), 32)
    clean(obj.get("version"), 24)
    clean(obj.get("description"), 280)
    if not isinstance(obj.get("entries"), list) or not 1 <= len(obj["entries"]) <= 10:
        raise ValueError("插件需要 1 至 10 个入口。")
    for e in obj["entries"]:
        if (
            not isinstance(e, dict)
            or e.keys() - {"label", "kind", "text"}
            or e.get("kind") not in ("prompt", "note", "task", "panel")
        ):
            raise ValueError("不支持的插件动作。")
        clean(e.get("label"), 50)
        clean(e.get("text"), 4000 if e["kind"] != "task" else 240)
    return obj


def discover(base):
    found = []
    path = base / "plugins"
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink():
        raise ValueError("插件目录不能使用符号链接。")
    for f in sorted(path.glob("*.json"))[:80]:
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > 128000:
                raise ValueError("文件不可用")
            plugin = check(json.loads(f.read_bytes()))
            if f.name != plugin["id"] + ".json":
                raise ValueError("文件名与插件编号不符。")
            found.append(plugin)
        except (ValueError, TypeError, OSError, RecursionError) as e:
            found.append({"name": f.name, "error": str(e)[:160], "id": "failed-" + f.name})
    return found


def inspect_file(raw):
    path = Path(raw)
    if (
        not path.is_absolute()
        or not path.is_file()
        or path.is_symlink()
        or path.stat().st_size > 128000
        or path.suffix.lower() != ".json"
    ):
        raise ValueError("请选择小于 128 KB 的 JSON 插件文件。")
    return check(json.loads(path.read_bytes()))


def install(base, manifest):
    item = check(manifest)
    directory = base / "plugins"
    directory.mkdir(exist_ok=True, mode=0o700)
    if directory.is_symlink():
        raise ValueError("插件目录不能使用符号链接。")
    raw = encode(item)
    if len(raw.encode()) > 128000:
        raise ValueError("插件过大。")
    path = directory / (item["id"] + ".json")
    if path.is_symlink():
        raise ValueError("插件文件不能使用符号链接。")
    import uuid

    tmp = directory / ("." + uuid.uuid4().hex + ".new")
    with tmp.open("x", encoding="utf-8") as f:
        f.write(raw)
    tmp.replace(path)
    return item
