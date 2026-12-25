"""Optional integration exercise. Uses real low-tier subscriptions on synthetic material only."""

import argparse
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.chat import Chat
from ailab3.store import Store
from ailab3.quota import Quota
from ailab3.providers import redact
from ailab3.knowledge import add


def wait(chat):
    until = time.monotonic() + 300
    while chat.status() and time.monotonic() < until:
        time.sleep(0.15)
    assert not chat.status()


def review(db, chat, topic, ids):
    """Real two-round test with a source outside the recent-message window."""
    if len(ids) < 2:
        raise ValueError("互评至少需要两家订阅。")
    record = db.post(topic, "样例", "archive", "样本 A 为 7.30，B 为 8.10。各测量一次，单位均为 eV。")
    k = add(db, topic, "question", "观测差是否足以建立显著性？", [record])
    task = db.add_task(topic, "检查差值与推断边界")
    with db.tx():
        for j in range(750):
            db.post(topic, "样例", "archive", f"仅作分页占位的无关记录 {j}。")
    prompt = (
        f"这是模拟练习。核对 #{record}、K{k} 和 T{task}。"
        "第一轮独立计算 B−A，保留两位小数和单位，指出不能推断的结论。"
        "第二轮请复核另一位成员的第一轮结果，在回答中列出对方记录编号和复算差值。"
        "每轮中文两句以内，无需工具，不提交修改。"
    )
    request = chat.send(topic, prompt, ids, rounds=2)
    wait(chat)
    rows = db.page(topic, after=request)["messages"]
    for row in rows:
        meta = row["meta"]
        print(
            row["id"],
            row["author"],
            row["kind"],
            meta.get("round"),
            redact(row["body"])[:300],
            meta.get("stats"),
            meta.get("trace"),
            flush=True,
        )
    first = [r for r in rows if r["meta"].get("round") == 1 and r["kind"] == "answer"]
    second = [r for r in rows if r["meta"].get("round") == 2 and r["kind"] == "answer"]
    assert len(first) == len(second) == len(ids)
    for row in first + second:
        meta = row["meta"]
        trace = meta["trace"]
        assert record in trace["messages"] and k in trace["cards"] and task in trace["tasks"]
        peer_ids = {r["id"] for r in first if r["author"] != row["author"]}
        seen = set(trace["messages"])
        if meta["round"] == 1:
            assert not seen.intersection(peer_ids)
        else:
            assert peer_ids.issubset(seen)
            assert any(str(n) in row["body"] for n in peer_ids)
        assert "0.8" in row["body"]
    print("PASS: independent first round, retrieved early source, peer reference in second round")


def main(keys, cross_check=False):
    assert set(keys) <= {"gpt", "claude", "gemini"}
    with tempfile.TemporaryDirectory(prefix="lab3-scenario-") as scratch:
        db = Store(scratch)
        chat = Chat(db, Quota(), lambda *args: None)
        topic = db.tree()[0]["id"]
        members = [m for m in db.members(topic) if m["provider"] in keys]
        ids = [m["id"] for m in members]
        try:
            if cross_check:
                return review(db, chat, topic, ids)
            chat.send(topic, "合成示例。请记下试样代号 LN-2076。不要使用任何工具，仅回复这个代号。", ids)
            wait(chat)
            chat.send(topic, "不要用任何工具。上一条试样代号是什么？仅回答代号。", ids)
            wait(chat)
            chat.send(
                topic,
                "请用工作台动作新建一个任务，标题为「验证积分误差」，并新建 note.md 内容为 abc123。不要调用 CLI 工具。",
                ids[:1],
                auto=True,
            )
            wait(chat)
            messages = db.page(topic)["messages"]
            for r in messages:
                if r["kind"] != "user":
                    meta = r["meta"]
                    print(
                        r["author"],
                        r["kind"],
                        redact(r["body"])[:140],
                        meta.get("stats"),
                        meta.get("resumed"),
                        str(meta.get("warnings"))[:70],
                        flush=True,
                    )
            print("actions", db.all("SELECT status,result FROM approvals"))
            assert all(
                len(
                    [
                        r
                        for r in messages
                        if r["author"] == m["name"] and r["kind"] == "answer" and "LN-2076" in r["body"]
                    ]
                )
                >= 2
                for m in members
            )
            assert db.tasks(topic)[0]["title"] == "验证积分误差"
            assert (db.room(topic) / "note.md").read_text().strip() == "abc123"
        finally:
            chat.close()
            db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "providers",
        nargs="+",
        choices=["gpt", "claude", "gemini"],
        help="Calls the selected real subscriptions.",
    )
    parser.add_argument(
        "--review", action="store_true", help="Run two rounds on synthetic measurements."
    )
    args = parser.parse_args()
    main(args.providers, args.review)
