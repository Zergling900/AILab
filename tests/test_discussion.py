"""Exercise the real controller with tiny scripted clients. No online calls."""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.app import App
from ailab3 import providers, work


def reply(body, name="gpt", sid="session-123", n=1):
    r = providers.Stream(name, lambda _: None)
    r.text = body
    r.session = sid
    r.model = "test-model"
    r.complete = True
    r.measure({"input_tokens": n * 800, "output_tokens": n * 30, "cached_input_tokens": n * 600})
    return r


def action(*actions):
    return "修改提议\n~~~ailab\n" + json.dumps(list(actions), ensure_ascii=False) + "\n~~~"


class Discussion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.calls = []
        self.events = []
        self.answer = lambda m, p, s, stop: reply("收到", m["provider"], "session-" + m["id"])

        def invoke(m, p, room, cancel, progress, session, retain):
            self.calls.append((m, p, session))
            return self.answer(m, p, session, cancel)

        self.app = App(temp.name, lambda event, p: self.events.append((event, p)), invoke)
        self.addCleanup(self.app.close)
        self.d = self.app.db
        self.t = self.d.tree()[0]["id"]
        self.people = {m["provider"]: m for m in self.d.members(self.t)}
        self.ids = [self.people[key]["id"] for key in ("gpt", "claude", "gemini")]

    def wait(self):
        with self.app.chat.lock:
            current = self.app.chat.active.get(self.t)
        if current:
            current["thread"].join(4)
        self.assertFalse(self.app.chat.status(), "discussion must stop")

    def send(self, body="请复核", recipients=None, **opts):
        result = self.app.call(
            "send",
            {
                "topic": self.t,
                "body": body,
                "recipients": self.ids[:1] if recipients is None else recipients,
                **opts,
            },
        )
        self.wait()
        return result

    def kinds(self, kind):
        return [r for r in self.d.page(self.t)["messages"] if r["kind"] == kind]

    def test_independent_multi_round(self):
        def answer(m, p, s, stop):
            return reply(
                ("第二轮-" if s else "第一轮-") + m["name"],
                m["provider"],
                "native-" + m["id"],
                2 if s else 1,
            )

        self.answer = answer
        self.send("独立检查", self.ids, rounds=2)
        self.assertEqual(len(self.calls), 6)
        for m, p, s in self.calls:
            for person in ("Claude", "Gemini", "GPT"):
                self.assertEqual("第一轮-" + person in p, bool(s and person != m["name"]))
            self.assertNotIn("第二轮-", p)
            self.assertEqual(p.count("独立检查"), 1)
        self.assertEqual(len(self.kinds("answer")), 6)
        latest = self.kinds("answer")[-1]
        self.assertTrue(latest["meta"]["resumed"])
        self.assertEqual(len(latest["meta"]["trace"]["messages"]), 2)

    def test_mentions_and_skip(self):
        self.answer = lambda m, p, s, c: reply("[skip]" if m["name"] == "Claude" else "one")
        self.send("@Claude @GPT 请讨论", self.ids, rounds=3)
        self.assertEqual(sorted(x[0]["name"] for x in self.calls), ["Claude", "GPT"])
        self.assertEqual(len(self.kinds("skip")), 1)
        self.assertFalse(self.kinds("error"))

    def test_mentions_only_in_the_leading_address(self):
        self.send("请评估这一段：@all，@Gemini。", previewed=True)
        self.assertEqual([m["name"] for m, *_ in self.calls], ["GPT"])
        self.send("@Claude请核对来源", self.ids[1:2], previewed=True)
        self.assertEqual(self.calls[-1][0]["name"], "Claude")
        self.send("@GPT、@Gemini 请讨论", self.ids[::2], previewed=True)
        self.assertEqual(sorted(m["name"] for m, *_ in self.calls[-2:]), ["GPT", "Gemini"])
        with self.assertRaisesRegex(ValueError, "点名"):
            self.send("@Cluade 只请你回答")
        with self.assertRaisesRegex(ValueError, "预览"):
            self.send("@全体 分析", previewed=True)
        self.assertEqual(len(self.calls), 4)

    def test_no_unrequested_invocations(self):
        self.send("本地笔记 @Gemini", note=True)
        with self.assertRaises(ValueError):
            self.send("多人", self.ids, auto=True)
        with self.assertRaises(ValueError):
            self.send("成员", recipients=[])
        self.assertEqual(self.calls, [])
        self.send("普通发言")
        self.assertNotIn("本地笔记", self.calls[-1][1])
        n = self.kinds("note")[0]["id"]
        self.send(f"请查#{n}的含义")
        self.assertIn("本地笔记", self.calls[-1][1])

    def test_paid_api_opt_in(self):
        m = self.people["deepseek"]
        self.assertFalse(m["enabled"])
        with self.assertRaises(ValueError):
            self.send("@DeepSeek 测试")
        self.d.add_member(self.t, m["name"], "deepseek", m["model"], enabled=True, mid=m["id"])
        with self.assertRaisesRegex(ValueError, "付费"):
            self.send("@全体 测试")
        self.assertFalse(self.calls)
        self.send("@DeepSeek 测试", paid=True)
        self.assertEqual([x[0]["provider"] for x in self.calls], ["deepseek"])
        self.assertFalse(self.d.all("SELECT * FROM sessions"))

    def test_cancel_before_late_reply(self):
        waiting = threading.Event()

        def answer(m, p, s, stop):
            waiting.set()
            stop.wait(2)
            return reply(
                action({"op": "task", "title": "late"}, {"op": "write", "path": "x", "text": "late"})
            )

        self.answer = answer
        self.app.chat.send(self.t, "请添加", self.ids[:1], auto=True)
        self.assertTrue(waiting.wait(2))
        with self.assertRaises(ValueError):
            self.app.chat.send(self.t, "不可重复", self.ids)
        self.app.chat.stop(self.t)
        self.wait()
        self.assertEqual(self.d.tasks(self.t), [])
        self.assertFalse(self.d.summary(self.t)["approvals"])
        self.assertFalse((self.d.room(self.t) / "x").exists())
        self.assertEqual(self.d.all("SELECT state FROM calls"), [{"state": "stopped"}])

    def test_daily_cap_shared_concurrently(self):
        self.d.set_pref("daily", 2)
        self.send("一次集体讨论", self.ids, rounds=2)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(sum(row["calls"] for row in self.d.usage()), 2)
        self.assertIn("每日", self.kinds("error")[-1]["body"])

    def test_quota_blocks_before_invoke(self):
        self.d.set_pref("quotaLimit", 80)
        self.app.quota.stamp = time.time()
        self.app.quota.data = {"gpt": [{"pct": 82, "reset": time.time() + 1800}]}
        self.send()
        self.assertFalse(self.calls)
        self.assertIn("上限", self.kinds("error")[0]["body"])
        self.app.quota.data = {"gpt": [{"pct": 1, "reset": time.time() - 3600}]}
        self.send()
        self.assertFalse(self.calls)
        self.assertIn("有效", self.kinds("error")[-1]["body"])

    def test_recovery_uses_same_frozen_material(self):
        old = self.d.post(self.t, "我", "note", "老记录 ALPHA")
        self.d.edit(self.t, focus="控制条件\n" + "示例" * 1700 + "最后一条约束")
        self.send("开场", self.ids[:2])
        self.assertIn("最后一条约束", self.calls[0][1])

        def answer(m, p, s, cancel):
            if s and m["provider"] == "gpt":
                time.sleep(0.08)
                raise RuntimeError("no rollout found for thread")
            return reply("本轮同伴的结果" if m["provider"] == "claude" else "已恢复")

        self.answer = answer
        self.send(f"请查#{old}的内容", self.ids[:2])
        self.assertEqual(len(self.calls), 5)
        _, prompt, s = self.calls[-1]
        self.assertIsNone(s)
        self.assertIn("最后一条约束", prompt)
        self.assertNotIn("本轮同伴的结果", prompt)
        self.assertEqual(prompt.count("老记录 ALPHA"), 1)
        self.assertEqual(prompt.count("本次用户消息"), 1)
        self.assertEqual(len(self.kinds("notice")), 1)

    def test_transient_failure_preserves_session(self):
        self.send()
        prev = self.d.one("SELECT sid FROM sessions")["sid"]

        def fail(*_):
            raise RuntimeError("upstream timeout")

        self.answer = fail
        self.send("发生故障")
        self.assertEqual(len(self.calls), 2)
        self.answer = lambda *_: reply("ok")
        self.send("继续")
        self.assertEqual(self.calls[-1][2], prev)
        self.assertIn("发生故障", self.calls[-1][1])
        self.assertNotIn("upstream timeout", self.calls[-1][1])

    def test_explicit_reset_scope_and_model_change(self):
        self.send()
        self.send()
        self.assertIsNotNone(self.calls[-1][2])
        self.d.reset(self.t, self.ids[0])
        self.send()
        self.assertIsNone(self.calls[-1][2])
        child = self.d.new("child")
        self.d.link(child, self.t, "merge")
        self.send()
        self.assertIsNone(self.calls[-1][2])
        self.d.link(child, None, "root")
        self.send()
        self.assertIsNone(self.calls[-1][2])
        self.d.add_member(self.t, "GPT", "gpt", "gpt-custom", "low", True, self.ids[0])
        self.send()
        self.assertIsNone(self.calls[-1][2])

    def test_review_gate_and_invalid_action(self):
        self.answer = lambda *_: reply(
            action(
                {"op": "task", "title": "准备"}, {"op": "write", "path": "lib/tool.py", "text": "x=1"}
            )
        )
        self.send()
        self.assertFalse(self.d.tasks(self.t))
        self.assertFalse((self.d.room(self.t) / "lib/tool.py").exists())
        queue = self.d.summary(self.t)["approvals"]
        self.assertEqual(len(queue), 2)
        for entry in queue:
            work.decide(self.d, self.t, entry["id"], True)
        self.assertEqual(len(self.d.tasks(self.t)), 1)
        self.assertEqual((self.d.room(self.t) / "lib/tool.py").read_text(), "x=1")
        self.answer = lambda *_: reply(
            action({"op": "task", "title": "bad"}, {"op": "terminal", "command": "bad"})
        )
        self.send(auto=True)
        self.assertEqual(len(self.d.tasks(self.t)), 1)
        self.assertTrue(self.kinds("answer")[-1]["meta"]["warnings"])

    def test_auto_only_scoped_modifications(self):
        self.answer = lambda *_: reply(
            action(
                {"op": "task", "title": "计划"},
                {"op": "knowledge", "category": "hypothesis", "text": "待核", "sources": []},
            )
        )
        self.send(auto=True)
        self.assertEqual(self.d.tasks(self.t)[0]["title"], "计划")
        self.assertFalse(self.d.summary(self.t)["cards"])
        pending = [a for a in self.d.summary(self.t)["approvals"] if a["status"] == "pending"]
        self.assertEqual(len(pending), 1)
        work.decide(self.d, self.t, pending[0]["id"], True)
        self.assertEqual(self.d.summary(self.t)["cards"][0]["sources"], [self.kinds("answer")[0]["id"]])
