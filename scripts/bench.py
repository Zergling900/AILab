"""Synthetic cold-open and seek measurements. No user data and no model calls."""

import json
import resource
import sys
import tempfile
import time
import statistics
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.store import Store, encode
from ailab3.knowledge import add
from ailab3.app import App


def timing(f, n=15):
    times = []
    for _ in range(n):
        start = time.perf_counter()
        f()
        times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 3)


def bench(n):
    with tempfile.TemporaryDirectory() as home:
        s = Store(home)
        tid = s.tree()[0]["id"]
        member = s.members(tid)[0]
        with s.tx():
            s.c.executemany(
                "INSERT INTO messages(topic,author,kind,body,ts) VALUES(?,?,?,?,?)",
                (
                    (
                        tid,
                        "样例",
                        "answer",
                        str(i) + " · " + "合成资料。这段内容仅用于读取基准。" * 11,
                        1000 + i,
                    )
                    for i in range(n)
                ),
            )
        s.close()
        start = time.perf_counter()
        s = Store(home)
        tree = s.tree()
        restart = (time.perf_counter() - start) * 1000
        assert tree[0]["count"] == n
        series = s.page(tid)
        assert len(series["messages"]) == min(n, 40) and series["messages"][-1]["id"] == n
        view = lambda: s.page(tid)
        first = lambda: s.visible(tid, 1)
        meta = lambda: s.summary(tid, compact=True)
        query = lambda: s.context(tid, "请回忆 #1 的内容。", member)
        total = s.one("SELECT sum(length(cast(body AS BLOB))) AS n FROM messages")["n"]
        context = query()
        broad = s.context(tid, "目前进展", member)
        assert "#1 " in context
        print(
            json.dumps(
                {
                    "records": n,
                    "reopen_ms": round(restart, 2),
                    "latest40_ms": timing(view),
                    "by_id_ms": timing(first),
                    "topic_ms": timing(meta),
                    "context_ms": timing(query),
                    "context_chars": len(context),
                    "broad_chars": len(broad),
                    "full_text_bytes": total,
                    "page_bytes": len(encode(series).encode()),
                    "peak_mb": round(
                        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                        / (1024**2 if sys.platform == "darwin" else 1024),
                        1,
                    ),
                }
            )
        )
        s.close()


def progress(n):
    """A short exchange followed by a large import must remain easy to find."""
    with tempfile.TemporaryDirectory() as home:
        app = App(home)
        s = app.db
        tid = s.tree()[0]["id"]
        s.post(tid, "我", "user", "问题", {"batch": "b", "lead": "a"})
        s.post(tid, "乙", "answer", "已核对", {"batch": "b", "part": "advice"})
        s.post(tid, "甲", "answer", "已回答", {"batch": "b", "part": "lead"})
        with s.tx():
            s.c.executemany(
                "INSERT INTO messages(topic,author,kind,body,ts) VALUES(?,?,?,?,?)",
                (
                    (tid, "样本", "archive", str(i) + "示例文本用于压力测试" * 25, i + 10)
                    for i in range(n)
                ),
            )

        def view():
            return app.call("progress", {"topic": tid})

        assert [r["body"] for r in view()["replies"]] == ["已回答"]
        print(
            json.dumps(
                dict(imported=n, progress_ms=timing(view), progress_bytes=len(encode(view()).encode()))
            )
        )
        app.close()


def panels():
    with tempfile.TemporaryDirectory() as home:
        store = Store(home)
        t = store.tree()[0]["id"]
        with store.tx():
            for i in range(220):
                store.add_task(t, f"样例任务 {i}", summary="甲乙丙" * 160)
                add(store, t, "hypothesis", str(i) + "对照组" * 220, [])
        full = lambda: encode(store.summary(t)).encode()
        compact = lambda: encode(store.summary(t, compact=True)).encode()
        print(
            json.dumps(
                dict(
                    tasks=220,
                    cards=220,
                    full_bytes=len(full()),
                    overview_bytes=len(compact()),
                    full_ms=timing(full),
                    overview_ms=timing(compact),
                )
            )
        )
        store.close()


if __name__ == "__main__":
    counts = sys.argv[1:] or ["1000", "100000"]
    for count in counts:
        bench(int(count))
    panels()
    progress(max(map(int, counts)))
