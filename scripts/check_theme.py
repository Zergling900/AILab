"""Check one or more theme plugins using the exact offline application importer."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import themes


def main():
    parser = argparse.ArgumentParser(description="校验 AILab3 / Adatom 通用主题")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    for path in args.files:
        try:
            theme = themes.parse(themes.file_bytes(path.absolute()))
            print(path.name, theme["name"], theme["id"], theme["version"], theme["mode"])
            for fg, bg, ratio in themes.ratios(theme["colors"]):
                print(f"  {fg} / {bg}  {ratio:.3f}")
        except (OSError, ValueError) as exc:
            print(f"{path.name} 校验失败，{exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
