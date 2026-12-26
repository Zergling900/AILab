"""Local, data-only Adatom v1 palette exchange. No project file or model access."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import unicodedata

from .store import encode

SCHEMA = "adatom.theme.v1"
MAX_BYTES = 32 * 1024
MAX_INSTALLED = 24
PRESETS = ("auto", "light", "dark", "paper", "violet")
BACKGROUNDS = ("surface", "quiet", "tint")
FOREGROUNDS = ("ink", "muted", "brand")
PAIRS = [(f, b) for f in FOREGROUNDS for b in BACKGROUNDS] + [("onBrand", "brand")]
META = {"schema", "id", "name", "version", "author", "mode", "colors", "radius", "readingFont"}


def luminance(color):
    def linear(channel):
        v = channel / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, bytes.fromhex(color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratios(colors):
    lum = {k: luminance(v) for k, v in colors.items()}
    for fg, bg in PAIRS:
        lo, hi = sorted((lum[fg], lum[bg]))
        yield fg, bg, (hi + 0.05) / (lo + 0.05)


def _label(text, maximum):
    if not isinstance(text, str) or not text or text.strip() != text:
        return False
    if any(c in "<>" or unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in text):
        return False
    return len(text.encode("utf-16-le")) <= 2 * maximum


def validate(item):
    if not isinstance(item, dict) or item.keys() - META:
        raise ValueError("请使用主题 JSON 对象，只填写指南列出的字段。")
    if item.get("schema") != SCHEMA:
        raise ValueError("需要 adatom.theme.v1 主题文件。")
    key = item.get("id")
    if (
        not isinstance(key, str)
        or len(key) > 64
        or key.startswith("adatom.")
        or not re.fullmatch(r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+", key)
    ):
        raise ValueError("id 请使用小写分段名，如 studio.indigo。adatom.* 为保留名称。")
    if not _label(item.get("name"), 32) or "author" in item and not _label(item["author"], 64):
        raise ValueError("请检查 name 和 author 的长度、首尾空白与不可见字符。")
    if not isinstance(item.get("version"), str) or not re.fullmatch(
        r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", item["version"]
    ):
        raise ValueError("version 需要三段数字，如 1.0.0。")
    if item.get("mode") not in ("light", "dark"):
        raise ValueError("mode 只能为 light 或 dark。")
    if item.get("readingFont", "system") not in ("system", "serif"):
        raise ValueError("readingFont 只能为 system 或 serif。")
    radius = item.get("radius", 7)
    if type(radius) not in (int, float) or not 3 <= radius <= 14 or radius != int(radius):
        raise ValueError("radius 需要 3 至 14 的整数。")
    colors = item.get("colors")
    if not isinstance(colors, dict) or colors.keys() != set((*BACKGROUNDS, *FOREGROUNDS, "onBrand")):
        raise ValueError("colors 须包含且只包含 surface、quiet、ink、muted、brand、onBrand 和 tint。")
    for name, value in colors.items():
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"{name} 请使用 #RRGGBB 六位颜色。")
    for bg in BACKGROUNDS:
        if (item["mode"] == "dark") != (luminance(colors[bg]) < 0.18):
            raise ValueError(f"{bg} 的亮度与 {item['mode']} 模式不符。")
    for fg, bg, ratio in ratios(colors):
        if ratio < 4.5:
            raise ValueError(f"{fg} 对 {bg} 的对比度为 {ratio:.3f}，需要达到 4.5。")
    return item


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("同一对象中不能有重复的字段名。")
        out[k] = v
    return out


def parse(raw):
    try:
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
            raise ValueError("主题须为非空 JSON，最多 32 KiB。")
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("请检查 UTF-8 编码和 JSON 层级。") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 第 {exc.lineno} 行第 {exc.colno} 列附近格式有误。") from exc
    return validate(data)


def file_bytes(raw, limit=MAX_BYTES):
    if not isinstance(raw, (str, Path)):
        raise ValueError("请选择本地 JSON 文件。")
    path = Path(raw)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".json"
        or not stat.S_ISREG(path.lstat().st_mode)
    ):
        raise ValueError("请选择普通 JSON 文件，不支持符号链接。")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("请选择普通 JSON 文件。")
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"文件过大，最多 {limit // 1024} KiB。")
    return data


def export(directory, item):
    theme = validate(item)
    if not isinstance(directory, str) or not Path(directory).is_absolute():
        raise ValueError("请选择导出文件夹。")
    name = theme["id"] + "-" + theme["version"] + ".adatom-theme.json"
    data = (json.dumps(theme, ensure_ascii=False, indent=2) + "\n").encode()
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            f = os.open(name, os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        except FileExistsError as exc:
            raise ValueError("该版本的文件已存在。请选择其他目录，或修改版本后再导出。") from exc
        with os.fdopen(f, "wb") as output:
            output.write(data)
    finally:
        os.close(fd)
    return name


def _size(value, default):
    return value if type(value) is int and 12 <= value <= 20 else default


def catalog(db):
    # Keep the catalog out of bootstrap, conversations and the research version stream.
    rows = {
        x["key"]: x["value"]
        for x in db.all(
            "SELECT key,value FROM preferences WHERE key IN ('theme','appearance') ORDER BY key"
        )
    }
    rev = hashlib.sha256(encode(rows).encode()).hexdigest()
    issues = 0

    def read(key, default):
        nonlocal issues
        try:
            return json.loads(rows[key]) if key in rows else default
        except (ValueError, RecursionError):
            issues += 1
            return default

    current = read("theme", "auto")
    data = read("appearance", {})
    if not isinstance(data, dict) or not isinstance(data.get("installed", []), list):
        data = {}
        issues += 1
    choices = []
    plugins = data.get("installed", [])
    issues += max(0, len(plugins) - MAX_INSTALLED)
    for item in plugins[:MAX_INSTALLED]:
        try:
            validate(item)
            if any(x["id"] == item["id"] for x in choices):
                issues += 1
            else:
                choices.append(item)
        except ValueError:
            issues += 1
    if current not in PRESETS and not any(x["id"] == current for x in choices):
        current = "auto"
        issues += 1
    for key in ("readingSize", "editorSize"):
        if key in data and _size(data[key], None) is None:
            issues += 1
    return dict(
        current=current,
        installed=choices,
        readingSize=_size(data.get("readingSize"), 16),
        editorSize=_size(data.get("editorSize"), 13),
        revision=rev,
        invalid=issues,
    )


def save(db, draft, revision):
    if not isinstance(draft, dict) or draft.keys() != {
        "installed",
        "current",
        "readingSize",
        "editorSize",
    }:
        raise ValueError("外观设置格式不正确。")
    installed = draft["installed"]
    if not isinstance(installed, list) or len(installed) > MAX_INSTALLED:
        raise ValueError("最多安装 24 个自定义主题。")
    ids = {validate(t)["id"] for t in installed}
    current = draft["current"]
    if (
        len(ids) != len(installed)
        or not isinstance(current, str)
        or current not in PRESETS
        and current not in ids
    ):
        raise ValueError("主题编号无效或重复。")
    if any(not _size(draft[k], None) for k in ("readingSize", "editorSize")):
        raise ValueError("字号需要 12 至 20 的整数。")
    with db.tx():
        prev = catalog(db)
        if revision != prev["revision"]:
            raise ValueError("其他操作已更新外观，请重新载入后再编辑。")
        db.run("INSERT OR REPLACE INTO preferences VALUES('theme',?)", encode(current))
        db.run(
            "INSERT OR REPLACE INTO preferences VALUES('appearance',?)",
            encode({k: v for k, v in draft.items() if k != "current"}),
        )
        return catalog(db)
