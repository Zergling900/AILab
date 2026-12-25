"""Explicit live diagnostic; no API key is required or sent."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import sys, time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.providers import DEFAULTS, invoke, redact


def check(key):
    name, model, effort = DEFAULTS[key]
    start = time.monotonic()
    with TemporaryDirectory(prefix="lab3-probe-") as root:
        try:
            result = invoke(
                dict(provider=key, model=model, effort=effort),
                "不要使用工具。本次为连接检查，仅回答字符串 LAB3-OK。",
                root,
                Event(),
                timeout=90,
            )
            print(
                name,
                model,
                result.model,
                result.text[:48],
                result.usage,
                result.usage_keys,
                round(time.monotonic() - start, 2),
                flush=True,
            )
            return "LAB3-OK" in result.text
        except Exception as e:
            print(name, redact(e), flush=True)
            return False


if __name__ == "__main__":
    keys = list(dict.fromkeys(sys.argv[1:]))
    if not keys or set(keys) - {"gpt", "claude", "gemini"}:
        sys.exit("本脚本会实际调用模型。请明确指定 gpt、claude 或 gemini 通道。")
    with ThreadPoolExecutor(3) as pool:
        sys.exit(0 if all(list(pool.map(check, keys))) else 1)
