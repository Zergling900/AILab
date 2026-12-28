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
        self.app.call("refresh")  # opt in before sending to the scripted clients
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

    def test_eight_large_replies_all_reach_second_round(self):
        self.d.set_pref("context", 3000)
        original = self.d.post(self.t, "我", "user", "对照条件" * 2000)
        ids = list(self.ids)
        for j in range(5):
            ids.append(self.d.add_member(self.t, f"测试{j}", "gpt", "gpt-fixture"))
        self.answer = lambda m, p, s, c: reply(
            "第二轮" if s else m["name"] + "来源" + "测试" * 1800,
            m["provider"],
            "native-" + m["id"],
            2 if s else 1,
        )
        self.send(f"根据#{original}讨论", ids, rounds=2)
        records = self.kinds("answer")
        one = {r["meta"]["member"]: r["id"] for r in records if r["meta"]["round"] == 1}
        two = [r for r in records if r["meta"]["round"] == 2]
        self.assertEqual((len(one), len(two)), (8, 8))
        for r in two:
            expected = {n for key, n in one.items() if key != r["meta"]["member"]}
            trace = r["meta"]["trace"]
            self.assertTrue(expected.issubset(set(trace["messages"])))
            self.assertTrue(expected.issubset(set(trace["clipped"])))
            self.assertIn(original, trace["messages"])

    def test_mutual_review_preserves_objection_and_ending_of_long_replies(self):
        def answer(m, p, s, stop):
            if s:
                return reply("OK")
            return reply("开始条件 " + "甲" * 4720 + "关键异议 ZYX1050" + "乙" * 4200 + "结尾R93")

        self.answer = answer
        self.send("互评", self.ids[:2], rounds=2)
        second = [p for m, p, s in self.calls if s]
        self.assertEqual(len(second), 2)
        for p in second:
            for term in ("开始条件", "关键异议 ZYX1050", "结尾R93", "截断"):
                self.assertIn(term, p)

    def test_one_lead_collects_independent_advice_without_extra_calls_or_helper_edits(self):
        def answer(m, prompt, sid, stop):
            if m["provider"] == "claude":
                return reply(
                    "保留异议，给出方案。\n~~~ailab\n"
                    '[{"op":"write","path":"plan.md","text":"proposal"}]\n~~~',
                    "claude",
                    "session-lead",
                )
            if m["provider"] == "gpt":
                return reply("核查结果X。" + action({"op": "task", "title": "不应创建"}))
            return reply("背景甲" * 1660 + "反例 DATA8953", "gemini")

        self.answer = answer
        order = [self.ids[1], self.ids[0], self.ids[2]]
        request = self.send("@Claude @GPT @Gemini 帮我写份方案", order, lead=order[0], previewed=True)
        self.assertEqual(len(self.calls), 3)
        for m, p, _ in self.calls[:2]:
            self.assertIn("仅本次独立", p)
            self.assertNotIn("DATA8953", p)
            self.assertNotIn("核查结果X", p)
        m, p, _ = self.calls[-1]
        self.assertEqual(m["id"], order[0])
        self.assertIn("核查结果X", p)
        self.assertIn("DATA8953", p)
        self.assertNotIn("不应创建", p)
        self.assertIn("仅本次由你主答", p)
        rows = self.kinds("answer")
        self.assertEqual([x["meta"]["part"] for x in rows], ["advice", "advice", "lead"])
        meta = rows[-1]["meta"]
        self.assertEqual(set(meta["opinions"]), {x["id"] for x in rows[:2]})
        self.assertEqual(meta["trace"]["request"], request)
        self.assertNotIn("_opinion_room", meta["trace"])
        self.assertEqual(len(self.d.summary(self.t)["approvals"]), 1)
        self.assertFalse(self.d.tasks(self.t))
        self.assertFalse((self.d.room(self.t) / "plan.md").exists())
        self.answer = lambda *_: reply("继续")
        self.send("继续", order[:1])
        self.assertEqual(self.calls[-1][2], "session-lead")
        self.assertNotIn("DATA8953", self.calls[-1][1])
        self.assertNotIn("核查结果X", self.calls[-1][1])
        self.send(f"请重读 #{rows[0]['id']}", order[:1])
        self.assertIn(rows[0]["id"], self.kinds("answer")[-1]["meta"]["trace"]["messages"])

    def test_real_empty_action_trailer_is_not_shared_as_an_error_or_opinion(self):
        raw = "1.63 eV\n\n~~~ailab\n[]\n~~~"
        self.answer = lambda *_: reply(raw)
        self.send("继续。只要数值和单位。")
        turn = self.kinds("answer")[0]
        self.assertEqual(turn["body"], "1.63 eV")
        self.assertFalse(turn["meta"]["warnings"])
        self.answer = lambda *_: reply("[skip]\n~~~ailab\n[]\n~~~")
        self.send("还有补充吗？", self.ids[:2], rounds=2)
        self.assertEqual(len(self.kinds("skip")), 2)
        self.assertEqual(len(self.calls), 3)
        self.assertFalse(self.d.summary(self.t)["approvals"])

    def test_advisory_failure_and_skip_do_not_count_as_agreement(self):
        def answer(m, p, s, c):
            if m["provider"] == "gemini":
                raise RuntimeError("synthetic client failure")
            return reply("[skip]" if m["provider"] == "claude" else "保留不确定性")

        self.answer = answer
        self.send("交给你处理", self.ids, lead=self.ids[0])
        self.assertEqual(len(self.calls), 3)
        p = self.calls[-1][1]
        self.assertIn("Claude：跳过", p)
        self.assertIn("Gemini：未能回复", p)
        self.assertNotIn("synthetic client failure", p)
        self.assertEqual(self.kinds("error")[0]["meta"]["part"], "advice")
        self.assertEqual(self.kinds("answer")[0]["meta"]["opinions"], [])

    def test_frozen_lead_and_expired_session_both_retain_advice(self):
        self.send("第一条")

        def answer(m, p, s, stop):
            if m["provider"] == "claude":
                self.d.post(self.t, "其他人", "answer", "不得混入的材料")
                return reply("反例D76", "claude")
            if s:
                raise RuntimeError("no rollout found for thread")
            return reply("新会话继续")

        self.answer = answer
        self.send("请协作", self.ids[:2], lead=self.ids[0])
        self.assertEqual(len(self.calls), 4)
        for m, p, _ in self.calls[2:]:
            self.assertEqual(m["id"], self.ids[0])
            self.assertNotIn("不得混入的材料", p)
            self.assertEqual(p.count("反例D76"), 1)
        self.assertFalse(self.kinds("error"))

    def test_invalid_lead_and_daily_budget_block_before_any_call(self):
        with self.assertRaisesRegex(ValueError, "协作"):
            self.send("@Claude @GPT 核对", self.ids[:2], lead=self.ids[0])
        with self.assertRaisesRegex(ValueError, "协作"):
            self.send("核对", self.ids, lead=self.ids[0], rounds=2)
        self.d.set_pref("daily", 2)
        with self.assertRaisesRegex(ValueError, "剩余"):
            self.send("改稿", self.ids, lead=self.ids[0])
        self.assertFalse(self.calls)
        self.assertFalse(self.kinds("user"))

    def test_stopping_during_advice_never_starts_the_lead(self):
        def answer(*_):
            self.app.call("stop", {"topic": self.t})
            return reply("不要采纳")

        self.answer = answer
        self.send("停止前的请求", self.ids[:2], lead=self.ids[0])
        self.assertEqual([x[0]["id"] for x in self.calls], self.ids[1:2])
        self.assertFalse(self.kinds("answer"))
        self.assertIn("停止", self.kinds("notice")[-1]["body"])

    def test_repeat_attachment_only_for_lost_session(self):
        (self.d.room(self.t) / "log.md").write_text("FILE_ONCE_42" * 180)

        def answer(m, p, s, c):
            if s and m["name"] == "Claude":
                raise RuntimeError("No conversation found with session ID: abcdef")
            return reply("还有补充", m["provider"], "session-" + m["id"])

        self.answer = answer
        self.send("讨论附件", self.ids[:2], files=["log.md"], rounds=2)
        self.assertEqual(len(self.calls), 5)
        for m, p, session in self.calls:
            self.assertEqual("FILE_ONCE_42" in p, not bool(session))
        self.assertFalse(self.kinds("error"))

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
                {"op": "task", "title": "准备"},
                {"op": "write", "path": "lib/tool.py", "text": "x=1"},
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

    def test_action_receipt_is_sent_once_without_copying_the_file(self):
        self.answer = lambda *_: reply(
            action({"op": "write", "path": "probe.md", "text": "UNSHARED_PAYLOAD"})
        )
        self.send("新建草稿", auto=True)
        answer_id = self.kinds("answer")[-1]["id"]
        self.answer = lambda *_: reply("收到")
        self.send("上次操作是否完成")
        self.assertIn("写入 probe.md", self.calls[-1][1])
        self.assertNotIn("UNSHARED_PAYLOAD", self.calls[-1][1])
        self.assertEqual(self.kinds("answer")[-1]["meta"]["trace"]["receipts"], [answer_id])
        self.send("继续")
        self.assertNotIn("写入 probe.md", self.calls[-1][1])

    def test_cannot_auto_pin_an_unseen_local_note(self):
        secret = self.d.post(self.t, "我", "note", "本机草稿")
        self.answer = lambda *_: reply(action({"op": "pin", "id": secret}))
        self.send("检验修改边界", auto=True)
        self.assertEqual(self.d.pins(self.t, 1, 100), [])
        self.assertTrue(self.kinds("answer")[-1]["meta"]["warnings"])
        self.send(f"置顶#{secret}", auto=True)
        self.assertEqual(self.d.pins(self.t, 1, 100)[0]["id"], secret)

    def test_human_correction_during_request_is_preserved(self):
        task = self.d.add_task(self.t, "校准频谱")

        def race(*_):
            time.sleep(0.002)
            self.d.task_state(self.t, task, "paused", "缺原始谱")
            return reply(action({"op": "state", "task": task, "state": "done"}))

        self.answer = race
        self.send(f"检查T{task}", auto=True)
        self.assertEqual(self.d.tasks(self.t)[0]["state"], "paused")
        self.assertTrue(self.kinds("answer")[-1]["meta"]["warnings"])
        self.answer = lambda *_: reply("收到")
        self.send("当前进度")
        self.assertIn("缺原始谱", self.calls[-1][1])
        self.send("其他问题")
        self.assertNotIn("缺原始谱", self.calls[-1][1])
        self.d.task_state(self.t, task, "done", "校准资料已核准")
        self.send("有没有更新")
        self.assertIn("校准资料已核准", self.calls[-1][1])
        self.send(f"回忆T{task}")
        self.assertIn("校准资料已核准", self.calls[-1][1])

    def test_evidence_action_cannot_cite_itself_by_default(self):
        self.answer = lambda *_: reply(
            action({"op": "knowledge", "category": "evidence", "text": "无据结论", "sources": []})
        )
        self.send()
        self.assertFalse(self.d.summary(self.t)["approvals"])
        self.assertIn("必须指向已有记录", self.kinds("answer")[-1]["meta"]["warnings"][0])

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
