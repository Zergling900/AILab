"""Validate a shareable API 1 manifest without opening the user's lab."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import host, plugins, themes


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON 含重复字段。")
        result[key] = value
    return result


def verify(path):
    # The authoring check adds portability and unambiguous JSON to the host's rules.
    data = themes.file_bytes(path.absolute(), limit=128000)
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    if isinstance(obj, dict) and "schema" in obj:
        raise ValueError("工作流清单使用 api 字段。主题请用 check_theme.py。")
    item = plugins.check(obj)
    ident = item["id"]
    if type(item["api"]) is not int:
        raise ValueError("api 必须是整数 1。")
    if ident != ident.strip() or not host.windows_name(ident):
        raise ValueError("请换一个在 Windows 和 Mac 均可用的插件编号。")
    with TemporaryDirectory() as root:
        base = Path(root).resolve()
        plugins.install(base, item)
        if plugins.discover(base) != [item]:
            raise ValueError("在临时目录安装后无法原样读取。")
    return item


def main():
    cli = argparse.ArgumentParser(description="离线检查 AILab3 工作流插件，不写入课题。")
    cli.add_argument("files", nargs="+", type=Path)
    bad = False
    for path in cli.parse_args().files:
        try:
            item = verify(path)
            print(path.name, item["id"], item["version"], "通过临时安装与重读")
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            print(path.name, "检查失败", exc, file=sys.stderr)
            bad = True
    return int(bad)


if __name__ == "__main__":
    raise SystemExit(main())
