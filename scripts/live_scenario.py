"""Optional integration exercise. Uses real low-tier subscriptions on synthetic material only."""

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.chat import Chat
from ailab3.store import Store
from ailab3.quota import Quota
from ailab3.providers import redact


def wait(chat):
    until = time.monotonic() + 300
    while chat.status() and time.monotonic() < until:
        time.sleep(0.15)
    assert not chat.status()


def main(keys):
    assert set(keys) <= {"gpt", "claude", "gemini"}
    with tempfile.TemporaryDirectory(prefix="lab3-scenario-") as scratch:
        db = Store(scratch)
        chat = Chat(db, Quota(), lambda *args: None)
        topic = db.tree()[0]["id"]
        members = [m for m in db.members(topic) if m["provider"] in keys]
        ids = [m["id"] for m in members]
        try:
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
    main(sys.argv[1:] or ["gpt", "claude", "gemini"])
