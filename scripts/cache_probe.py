"""Compare stateless replay with real native resume, using an empty scratch room."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from tempfile import TemporaryDirectory
import sys, time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.providers import DEFAULTS, invoke, redact, counts


def check(key):
    m, model, effort = DEFAULTS[key]
    member = dict(provider=key, model=model, effort=effort)
    prompt = "不要使用工具。这是合成的缓存测试，样品编号为 LK-417。只回复编号，别加解释。"
    with TemporaryDirectory(prefix="ailab3-cache-") as root:

        def one(label, s, session=None, prev=None):
            start = time.monotonic()
            result = invoke(member, s, root, Event(), timeout=100, session=session, retain=True)
            u = result.raw
            fresh = counts(u)
            if prev and key != "claude":
                delta = {k: v - prev.get(k, 0) for k, v in u.items()}
                if min(delta.values(), default=0) >= 0:
                    fresh = counts(delta)
            print(
                key,
                label,
                "ok" if "LK-417" in result.text else "miss",
                bool(result.session),
                result.session == session,
                round(time.monotonic() - start, 2),
                u,
                "turn",
                fresh,
                flush=True,
            )
            return result

        try:
            a = one("first", prompt)
            one("fresh", prompt)
            if not a.session:
                raise ValueError("missing session")
            b = one("resume", "先前的样品编号是什么？只回答编号。", a.session, a.raw)
            return "LK-417" in b.text
        except Exception as e:
            print(m, redact(e), flush=True)
            return False


if __name__ == "__main__":
    keys = list(dict.fromkeys(sys.argv[1:]))
    if not keys or set(keys) - {"gpt", "claude", "gemini"}:
        sys.exit("本脚本会实际调用模型。请明确指定 gpt、claude 或 gemini 通道。")
    with ThreadPoolExecutor(3) as pool:
        sys.exit(0 if all(list(pool.map(check, keys))) else 1)
