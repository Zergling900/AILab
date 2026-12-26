"""Reproducible, synthetic packet test. CLI calls require explicit --live targets."""

import argparse
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.app import App
from ailab3 import knowledge, providers


def scenario(targets):
    live = bool(targets)
    targets = targets or ("gpt", "claude", "gemini")
    with TemporaryDirectory(prefix="ailab3-delta-") as root:
        sent = []

        def run(m, prompt, cwd, cancel, progress, session, retain):
            sent.append((m["name"], prompt, session))
            if live:
                return providers.invoke(
                    m, prompt, cwd, cancel, progress, session=session, retain=retain, timeout=105
                )
            r = providers.Stream(m["provider"], progress)
            r.session = "unit-" + m["id"]
            r.complete = True
            r.text = "记录已收到"
            return r

        app = App(root, invoke=run)
        try:
            d = app.db
            tid = d.tree()[0]["id"]
            members = [m for m in d.members(tid) if m["provider"] in targets]
            keys = [m["id"] for m in members]
            d.set_pref("context", 6000)
            d.set_pref("daily", len(members) * 4)
            for m in members:
                note = app.call("memory.memo", dict(topic=tid, member=m["id"]))
                app.call(
                    "memory.memo.save",
                    dict(
                        topic=tid,
                        member=m["id"],
                        body="待核代号 样例_" + m["name"],
                        version=note["version"],
                        scope=note["scope"],
                    ),
                )
            old = d.post(tid, "样例", "archive", "虚构的测量，首轮参考值为 18 meV。")
            first = knowledge.add(d, tid, "decision", "当前采用的标定值为 18 meV。", [old])
            with d.tx():
                for j in range(120):
                    d.post(
                        tid,
                        "填充",
                        "archive",
                        f"第 {j + 1} 条合成背景。" + "不同试件的独立测量仅供参考。" * 21,
                    )

            def ask(tag, n, k):
                sent.clear()
                mid = app.chat.send(
                    tid,
                    "这是假数据测试。仅答当前采用的标定值和有效 K 编号，格式为「数字 meV K编号」，不复述个人备忘，不用工具。",
                    keys,
                )
                with app.chat.lock:
                    job = app.chat.active.get(tid)
                if job:
                    job["thread"].join(245)
                assert not app.chat.status()
                rows = d.page(tid, after=mid)["messages"]
                errors = [providers.redact(r["body"])[:150] for r in rows if r["kind"] == "error"]
                if errors:
                    print("call failed", errors, flush=True)
                answers = [r for r in rows if r["kind"] == "answer"]
                for r in answers:
                    a = r["meta"]
                    stats = a["stats"]
                    valid = not live or (
                        re.findall(r"(?<![\d.])(\d+)\s*meV\b", r["body"], re.I) == [str(n)]
                        and re.findall(r"K\s*(\d+)(?!\d)", r["body"], re.I) == [str(k)]
                    )
                    print(
                        tag,
                        r["author"],
                        "OK" if valid else "MISS",
                        "resumed",
                        a["resumed"],
                        "chars",
                        a["chars"],
                        "input",
                        stats.get("input"),
                        "cached",
                        stats.get("cached"),
                        "v",
                        a["trace"]["memory"]["through"],
                        flush=True,
                    )
                    assert valid, "current value or valid source ID absent"
                assert len(answers) == len(members)
                for name, prompt, session in sent:
                    for m in members:
                        assert ("样例_" + m["name"] in prompt) == (m["name"] == name and not session)
                    if tag == "fix":
                        assert "47 meV" in prompt and f"K{first} 已由 K{k}" in prompt
                    if tag == "stable" and session:
                        assert (
                            "课题变更" not in prompt and "校正后采用 47 meV，取代初版。" not in prompt
                        )
                return sum(r["meta"]["chars"] for r in answers)

            start = time.monotonic()
            total = ask("base", 18, first)
            second_source = d.post(tid, "数据核对", "archive", "同一个样品重新标定后的参考是 47 meV。")
            current = knowledge.add(
                d, tid, "decision", "校正后采用 47 meV，取代初版。", [second_source], first
            )
            delta = ask("fix", 47, current)
            stable = ask("stable", 47, current)
            print(
                "Total supplied chars by stage",
                total,
                delta,
                stable,
                "seconds",
                round(time.monotonic() - start, 2),
            )
            assert delta < total and stable < total
        finally:
            app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        nargs="+",
        choices=["gpt", "claude", "gemini"],
        help="use real low-cost subscription clients on synthetic input only",
    )
    scenario(parser.parse_args().live)
