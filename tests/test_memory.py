"""Exercise actual message construction, privacy boundaries and delivery receipts."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import knowledge, memory, providers, work
from ailab3.app import App
from ailab3.store import Store


def proposal(text, **extra):
    return (
        "已准备建议。\n~~~ailab\n"
        + json.dumps([{"op": "memo", "text": text, **extra}], ensure_ascii=False)
        + "\n~~~"
    )


class MemoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []
        self.handler = lambda *_: "已收到"
        self.open()
        self.t = self.d.tree()[0]["id"]
        self.a, self.b, self.c, self.ds = [p["id"] for p in self.d.members(self.t)]

    def open(self):
        self.app = App(self.root, invoke=self.invoke)
        self.app.call("refresh")  # opt in before sending to the scripted clients
        self.d = self.app.db

    def tearDown(self):
        self.app.close()

    def invoke(self, m, prompt, room, stop, progress, session, retain):
        self.calls.append((m["id"], session, prompt))
        out = providers.Stream(m["provider"], progress)
        out.complete = True
        out.session = "client-" + m["id"]
        out.text = self.handler(m, prompt, session, stop)
        return out

    def api(self, method, **args):
        return self.app.call(method, {"topic": self.t, **args})

    def send(self, ids=None, body="继续", **opts):
        mid = self.api("send", body=body, recipients=ids or [self.a], **opts)
        with self.app.chat.lock:
            job = self.app.chat.active.get(self.t)
        if job:
            job["thread"].join(5)
        self.assertFalse(self.app.chat.status())
        return self.d.page(self.t, after=mid)["messages"]

    def write(self, member, text):
        prev = self.api("memory.memo", member=member)
        return self.api(
            "memory.memo.save", member=member, version=prev["version"], scope=prev["scope"], body=text
        )

    def state(self, member):
        return next(x for x in self.api("memory.status")["members"] if x["id"] == member)

    def check_private(self, needle):
        for key in ("bootstrap", "topic", "messages", "memory.status", "status", "usage"):
            self.assertNotIn(needle, json.dumps(self.api(key), ensure_ascii=False), key)
        for table in ("messages", "events", "calls", "sessions"):
            self.assertNotIn(needle, str(self.d.all("SELECT * FROM " + table)), table)

    def test_same_provider_memos_isolated_in_parallel_and_after_restart(self):
        alt = self.d.add_member(self.t, "Twin", "gpt", "gpt-test")
        self.write(self.a, "LOCAL_SPRING")
        self.write(alt, "LOCAL_WINTER")
        self.send([self.a, alt, self.c], rounds=2)
        self.assertEqual(len(self.calls), 6)
        for who, sid, p in self.calls:
            self.assertEqual("LOCAL_SPRING" in p, who == self.a and not sid)
            self.assertEqual("LOCAL_WINTER" in p, who == alt and not sid)
        self.check_private("LOCAL_SPRING")
        self.app.close()
        self.open()
        self.assertEqual(self.api("memory.memo", member=alt)["body"], "LOCAL_WINTER")
        self.send([alt])
        self.assertTrue(self.calls[-1][1])
        self.assertNotIn("LOCAL_WINTER", self.calls[-1][2])
        self.api("reset", id=alt)
        self.send([alt])
        self.assertIn("LOCAL_WINTER", self.calls[-1][2])
        self.assertNotIn("LOCAL_SPRING", self.calls[-1][2])

    def test_profile_is_opt_in_stale_edits_fail_and_withdrawal_restarts(self):
        self.assertFalse(self.api("memory.profile")["body"])
        self.send()
        self.api("memory.profile.save", body="研究偏好-P74", version=0)
        with self.assertRaisesRegex(ValueError, "重新"):
            self.api("memory.profile.save", body="旧编辑", version=0)
        self.send()
        self.assertIsNone(self.calls[-1][1])
        self.assertIn("研究偏好-P74", self.calls[-1][2])
        self.check_private("研究偏好-P74")
        self.send()
        self.assertNotIn("研究偏好-P74", self.calls[-1][2])
        self.assertTrue(self.calls[-1][1])
        new = self.d.new("独立方向")
        self.t, old = new, self.t
        self.send([self.d.members(new)[0]["id"]])
        self.assertIn("研究偏好-P74", self.calls[-1][2])
        self.api("memory.profile.save", body="", version=1)
        self.t = old
        self.send()
        self.assertIsNone(self.calls[-1][1])
        self.assertNotIn("研究偏好-P74", self.calls[-1][2])

    def test_memo_cannot_target_another_member_or_follow_a_branch(self):
        self.write(self.a, "专有方向-A")
        other = self.d.new("别的课题", self.t)
        who = self.d.members(other)[0]["id"]
        with self.assertRaises(ValueError):
            self.api("memory.memo", member=who)
        self.assertFalse(self.api("memory.memo", topic=other, member=who)["body"])
        self.handler = lambda *_: proposal("越权", member=self.b)
        rows = self.send(auto=True)
        self.assertTrue(rows[-1]["meta"]["warnings"])
        self.assertFalse(self.d.all("SELECT * FROM approvals"))
        self.assertEqual(self.api("memory.memo", member=self.a)["body"], "专有方向-A")
        self.assertFalse(self.api("memory.memo", member=self.b)["body"])

    def test_private_suggestion_needs_consent_only_updates_author_and_never_becomes_a_receipt(self):
        secret = "ISOLATED-MEMO-83"
        self.handler = lambda *_: proposal(secret)
        self.send(body="为自己建立备忘", auto=True)
        self.assertFalse(self.state(self.a)["memo"])
        key = self.d.one("SELECT id FROM approvals WHERE status='pending'")["id"]
        self.assertEqual(self.api("action", key=key)["action"]["text"], secret)
        self.check_private(secret)
        self.api("decide", key=key, accept=True)
        self.assertNotIn(secret, str(self.d.all("SELECT * FROM approvals")))
        self.handler = lambda *_: "继续"
        self.send([self.a, self.b])
        for mid, _, p in self.calls[-2:]:
            self.assertEqual(secret in p, mid == self.a)
            self.assertNotIn("已更新成员备忘", p)
        self.check_private(secret)
        self.write(self.a, "")
        self.send()
        self.assertIsNone(self.calls[-1][1])
        self.assertNotIn(secret, self.calls[-1][2])

    def test_conflict_rejection_and_malformed_private_proposal(self):
        self.handler = lambda *_: proposal("旧稿机密")
        self.send()
        key = self.d.one("SELECT id FROM approvals")["id"]
        self.write(self.a, "本人新稿")
        with self.assertRaises(ValueError):
            self.api("decide", key=key, accept=True)
        self.api("decide", key=key, accept=False)
        self.assertEqual(self.api("memory.memo", member=self.a)["body"], "本人新稿")
        self.handler = lambda *_: proposal("误入公共记录")[:-3]
        self.send()
        self.check_private("误入公共记录")
        self.handler = lambda *_: "继续"
        self.send([self.b])
        self.assertNotIn("误入公共记录", self.calls[-1][2])

    def test_private_memo_held_after_detach_until_owner_confirms(self):
        child = self.d.new("合并来源")
        self.d.link(child, self.t, "merge")
        self.write(self.a, "只有合并后知道的量")
        self.send()
        self.d.link(child, None, "root")
        self.send()
        self.assertIsNone(self.calls[-1][1])
        self.assertNotIn("只有合并后知道的量", self.calls[-1][2])
        self.assertTrue(self.state(self.a)["held"])
        self.write(self.a, "复核后的可用量")
        self.send()
        self.assertIn("复核后的可用量", self.calls[-1][2])

    def test_sessions_off_or_stateless_api_rebuilds_only_own_input(self):
        m = self.d.members(self.t)[-1]
        self.d.add_member(self.t, m["name"], "deepseek", m["model"], mid=self.ds)
        self.write(self.ds, "独立API-79")
        for _ in range(2):
            self.send([self.ds], paid=True)
        for _, sid, p in self.calls:
            self.assertIsNone(sid)
            self.assertIn("独立API-79", p)
        self.send()
        self.assertNotIn("独立API-79", self.calls[-1][2])
        self.d.set_pref("session", False)
        self.d.set_pref("session", True)
        self.send()
        self.assertIsNone(self.calls[-1][1])

    def test_replacement_and_retirement_travel_once_without_native_reset(self):
        original = knowledge.add(self.d, self.t, "hypothesis", "旧说法", [])
        self.send([self.a, self.b])
        new = knowledge.add(self.d, self.t, "risk", "温度控制未核", [], original)
        self.send()
        self.assertTrue(self.calls[-1][1])
        self.assertIn(f"K{original} 已由 K{new} 取代", self.calls[-1][2])
        self.assertEqual(self.calls[-1][2].count("温度控制未核"), 1)
        self.assertNotIn("旧说法", self.calls[-1][2])
        self.assertEqual(self.state(self.a)["version"], 2)
        self.assertEqual(self.state(self.b)["version"], 1)
        self.send()
        self.assertNotIn("温度控制未核", self.calls[-1][2])
        knowledge.retire(self.d, self.t, new)
        self.send([self.a, self.b])
        for _, sid, p in self.calls[-2:]:
            self.assertTrue(sid)
            self.assertIn(f"K{new} 已归档", p)
            self.assertNotIn("温度控制未核", p)
        self.assertEqual(self.state(self.b)["version"], 3)
        self.assertIsNone(self.state(self.c)["version"])

    def test_urgent_notice_overtakes_ordinary_backlog_and_no_holes(self):
        self.d.set_pref("context", 3000)
        k = knowledge.add(self.d, self.t, "hypothesis", "早期假设", [])
        self.send()
        for i in range(37):
            knowledge.add(self.d, self.t, "hypothesis", f"普通事项-{i} " + "背景" * 64, [])
        replacement = knowledge.add(self.d, self.t, "risk", "关键的校正量", [], k)
        rows = self.send()
        self.assertIn("关键的校正量", self.calls[-1][2])
        self.assertIn("待递交", self.calls[-1][2])
        self.assertIn(replacement, rows[-1]["meta"]["trace"]["cards"])
        sync = rows[-1]["meta"]["trace"]["memory"]
        self.assertLess(sync["through"], sync["version"])
        deliveries = list(sync["changes"])
        for _ in range(15):
            if sync["version"] == sync["through"]:
                break
            rows = self.send()
            sync = rows[-1]["meta"]["trace"]["memory"]
            deliveries.extend(sync["changes"])
        self.assertEqual(sorted(deliveries), list(range(2, 40)))
        self.assertEqual(self.state(self.a)["version"], 39)
        self.send()
        self.assertNotIn("课题变更", self.calls[-1][2])

    def test_edit_during_inference_is_deferred_even_for_slow_peers(self):
        self.send([self.a, self.b])

        def change(m, *_):
            if m["id"] == self.a:
                knowledge.add(self.d, self.t, "question", "迟来的审查结果", [])
            return "完成"

        self.handler = change
        self.send([self.a, self.b])
        for _, _, p in self.calls[-2:]:
            self.assertNotIn("迟来的审查结果", p)
        self.assertEqual(self.state(self.b)["version"], 0)
        self.handler = lambda *_: "[skip]"
        self.send([self.a, self.b])
        for mid, _, p in self.calls[-2:]:
            self.assertIn("迟来的审查结果", p)
            self.assertEqual(self.state(mid)["version"], 1)

    def test_transient_failure_and_cancel_do_not_consume_new_version(self):
        self.send()
        knowledge.add(self.d, self.t, "question", "需补发变更", [])

        def error(*_):
            raise RuntimeError("temporary unavailable")

        self.handler = error
        self.send()
        self.assertEqual(self.state(self.a)["version"], 0)

        def stop(m, p, s, cancel):
            cancel.set()
            return "晚到的答复"

        self.handler = stop
        self.send()
        self.assertEqual(self.state(self.a)["version"], 0)
        self.handler = lambda *_: "补发已收到"
        rows = self.send()
        self.assertIn("需补发变更", self.calls[-1][2])
        self.assertFalse(rows[-1]["meta"]["resumed"])
        self.assertEqual(self.state(self.a)["version"], 1)

    def test_lost_session_recovery_keeps_original_version_and_own_memo(self):
        self.write(self.a, "只给A的备忘")
        self.write(self.b, "只给B的备忘")
        self.send()
        knowledge.add(self.d, self.t, "question", "快照内", [])

        def gone(m, p, s, *_):
            if s:
                knowledge.add(self.d, self.t, "question", "快照外", [])
                raise RuntimeError("no rollout found for thread")
            return "已恢复"

        self.handler = gone
        self.send()
        _, sid, p = self.calls[-1]
        self.assertIsNone(sid)
        self.assertIn("快照内", p)
        self.assertNotIn("快照外", p)
        self.assertNotIn("只给B的备忘", p)
        self.assertIn("只给A的备忘", p)
        self.assertEqual(self.state(self.a)["version"], 1)
        self.handler = lambda *_: "ok"
        self.send()
        self.assertIn("快照外", self.calls[-1][2])

    def test_knowledge_and_task_changes_are_scoped_and_revision_chain_correct(self):
        other = self.d.new("其他")
        unrelated = knowledge.add(self.d, other, "risk", "独立课题-AB", [])
        self.send()
        self.assertNotIn("独立课题-AB", self.calls[-1][2])
        self.d.link(other, self.t, "merge")
        self.send()
        self.assertIn("独立课题-AB", self.calls[-1][2])
        n = knowledge.add(self.d, other, "risk", "新的假说", [], unrelated)
        newest = knowledge.add(
            self.d, other, "decision", "校对完毕", [self.d.post(other, "我", "user", "正式数据")], n
        )
        task = self.d.add_task(other, "测量误差")
        self.d.task_state(other, task, "doing", "尚在计算")
        self.d.task_state(other, task, "done", "独立残差-RF")
        self.send()
        p = self.calls[-1][2]
        self.assertIn("校对完毕", p)
        self.assertNotIn("新的假说", p)
        self.assertEqual(p.count("独立残差-RF"), 1)
        self.assertNotIn("尚在计算", p)
        self.send(body=f"检查 K{unrelated}")
        self.assertIn(f"以 K{newest} 为准", self.calls[-1][2])
        self.d.link(other, None, "root")
        self.send()
        self.assertNotIn("独立残差-RF", self.calls[-1][2])
        self.assertNotIn("校对完毕", self.calls[-1][2])
        self.assertFalse(self.calls[-1][1])

    def test_minimum_budget_still_contains_citations_and_privacy_metadata(self):
        self.d.set_pref("context", 3000)
        self.write(self.a, "专用" * 240)
        self.api("memory.profile.save", body="偏好" * 160, version=0)
        self.send()
        self.d.reset(self.t, self.a)
        for _ in range(7):
            knowledge.add(self.d, self.t, "risk", "重要" * 720, [])
        m = self.d.post(self.t, "我", "archive", "唯一证据" + "测量" * 2000)
        view = memory.View.read(self.d, self.t)
        trace = {}
        text = self.d.context(
            self.t, f"请核对 #{m}", {"_memory": view.capture(self.d, self.t, self.a)}, trace=trace
        )
        self.assertIn("唯一证据", text)
        self.assertIn("重要", text)
        self.assertIn("偏好", text)
        self.assertLessEqual(len(text), 3000)
        self.assertTrue(trace["memory"]["clipped"])
        self.assertLess(trace["memory"]["through"], view.head)
        self.assertNotIn("专用", str(trace))

    def test_members_have_bounded_notes_and_no_external_access_via_work_actions(self):
        with self.assertRaises(ValueError):
            self.write(self.a, "字" * 481)
        with self.assertRaises(ValueError):
            self.api("memory.profile.save", body="x" * 321, version=0)
        self.write(self.a, "新内容")
        with self.assertRaises(ValueError):
            self.api("memory.memo.save", member=self.a, version=0, body="覆盖", scope="x")
        for op in ({"op": "memory.profile.save", "body": "x"}, {"op": "memo", "text": "x"}):
            with self.assertRaises(ValueError):
                work.prepare(self.d, self.t, op, {})

    def test_rollbacks_and_restart_upgrade_do_not_create_fake_deltas(self):
        with self.assertRaises(ValueError):
            with self.d.tx():
                self.d.add_task(self.t, "未提交")
                knowledge.add(self.d, self.t, "risk", "未提交", [])
                raise ValueError()
        self.assertEqual(self.api("memory.status")["version"], 0)
        with tempfile.TemporaryDirectory() as folder:
            with patch("ailab3.memory.init", lambda d: None):
                old = Store(folder)
                tid = old.tree()[0]["id"]
                source = old.post(tid, "样本", "archive", "旧版记录")
                knowledge.add(old, tid, "evidence", "旧版证据", [source])
                old.add_task(tid, "旧任务")
                old.close()
            for _ in range(2):
                new = Store(folder)
                self.assertEqual(memory.status(new, tid)["version"], 2)
                self.assertEqual(new.visible(tid, source)["body"], "旧版记录")
                self.assertEqual(knowledge.cards(new, tid)[0]["body"], "旧版证据")
                new.close()

    def test_no_resend_for_topic_word_but_explicit_or_quoted_requests_always_win(self):
        phrase = "温度标定方案"
        k = knowledge.add(self.d, self.t, "hypothesis", phrase + "以等温点为准", [])
        for body, expected in [
            ("温度标定应注意什么", True),
            ("温度标定再讨论一次", False),
            (f"复读 K{k}", True),
            (f"请找「{phrase}」", True),
        ]:
            rows = self.send(body=body)
            self.assertEqual(k in rows[-1]["meta"]["trace"]["cards"], expected)
            self.assertEqual("以等温点为准" in self.calls[-1][2], expected)
        self.api("reset", id=self.a)
        self.send(body="温度标定怎么做")
        self.assertIsNone(self.calls[-1][1])
        self.assertIn("以等温点为准", self.calls[-1][2])

    def test_short_summary_does_not_prevent_a_longer_excerpt_when_requested(self):
        k = knowledge.add(self.d, self.t, "risk", "校准异常" + "宽" * 540 + "尾标X", [])
        row = self.send()[-1]
        self.assertIn(f"K{k}", row["meta"]["trace"]["memory"]["clipped"])
        self.assertNotIn("尾标X", self.calls[-1][2])
        self.send(body="校准异常怎么办")
        self.assertIn("校准异常宽", self.calls[-1][2])
        row = self.send(body=f"再读 K{k}")[-1]
        self.assertNotIn(f"K{k}", row["meta"]["trace"]["memory"]["clipped"])
        self.assertIn("尾标X", self.calls[-1][2])

    def test_multi_id_corrected_values_and_completed_tasks_render_once(self):
        self.send()
        a = knowledge.add(self.d, self.t, "risk", "应保留原始基准", [])
        t = self.d.add_task(self.t, "任务旧编号")
        self.d.task_state(self.t, t, "done", "任务真实结果")
        body = f"确认 K{a} 和 T{t}"
        for i in range(2):
            trace = self.send(body=body)[-1]["meta"]["trace"]
            self.assertEqual(trace["tasks"], [t])
            self.assertEqual(trace["cards"], [a])
            self.assertEqual(self.calls[-1][2].count("应保留原始基准"), 1)
            self.assertEqual(self.calls[-1][2].count("任务真实结果"), 1)
            self.assertEqual(bool(trace["memory"]["changes"]), not i)

    def test_older_risk_decision_and_successor_survive_recent_questions(self):
        source = self.d.post(self.t, "甲", "archive", "条件记录")
        k = knowledge.add(self.d, self.t, "decision", "撤回原始结论X", [source])
        live = knowledge.add(self.d, self.t, "decision", "B 校准后需复查", [source], k)
        risk = knowledge.add(self.d, self.t, "risk", "反例与局限-3", [])
        for j in range(89):
            knowledge.add(self.d, self.t, "question", f"步骤检查第{j}项", [])
        trace = self.send(body="对每一步骤检查")[-1]["meta"]["trace"]
        self.assertIn(risk, trace["cards"])
        self.assertIn(live, trace["cards"])
        self.assertNotIn(k, trace["cards"])
        trace = self.send(body=f"K{k} 是否有效")[-1]["meta"]["trace"]
        self.assertTrue(set([k, live]).issubset(trace["cards"]))
        self.assertIn(f"以 K{live} 为准", self.calls[-1][2])
        self.assertIn("B 校准后需复查", self.calls[-1][2])

    def test_log_pointer_cannot_land_on_unrelated_version(self):
        other = self.d.new("不可见")
        self.d.set_pref("context", 3000)
        self.send()
        seqs = []
        for j in range(6):
            knowledge.add(self.d, self.t, "risk", f"问题{j}" + ("详" * 330), [])
            seqs.append(self.api("memory.status")["version"])
            knowledge.add(self.d, other, "hypothesis", "在其他主题", [])
        seen = []
        for _ in range(8):
            sync = self.send()[-1]["meta"]["trace"]["memory"]
            self.assertIn(sync["through"], seqs)
            seen.extend(sync["changes"])
            if sync["through"] == sync["version"]:
                break
        self.assertEqual(seen, seqs)
        self.assertNotIn("在其他主题", self.calls[-1][2])

    def test_eighteen_updates_per_lane_are_acknowledged_without_false_gap(self):
        self.send()
        for j in range(18):
            knowledge.add(self.d, self.t, "risk", f"异议{j}", [])
        knowledge.add(self.d, self.t, "question", "第十九个", [])
        sync = self.send()[-1]["meta"]["trace"]["memory"]
        self.assertEqual(len(sync["changes"]), 19)
        self.assertEqual((sync["through"], sync["version"]), (19, 19))
        self.assertNotIn("待递交", self.calls[-1][2])

    def test_incomplete_unfenced_memo_and_resolved_review_do_not_copy_personal_text(self):
        self.handler = lambda *_: '[{"op":"memo","text":"供应稿X"}'
        self.send()
        self.check_private("供应稿X")
        self.handler = lambda *_: proposal("新建议Y")
        self.send()
        key = self.d.one("SELECT id FROM approvals")["id"]
        self.api("decide", key=key, accept=True)
        self.assertNotIn("新建议Y", str(self.api("action", key=key)))
        self.assertEqual(self.api("memory.memo", member=self.a)["body"], "新建议Y")

    def test_only_identical_public_baselines_share_work(self):
        self.write(self.b, "B-ONLY")
        with patch.object(self.d, "context", wraps=self.d.context) as ctx:
            self.send([self.a, self.b, self.c])
            self.assertEqual(ctx.call_count, 2)
        for who, _, p in self.calls:
            self.assertEqual("B-ONLY" in p, who == self.b)
        knowledge.add(self.d, self.t, "risk", "需要补发", [])
        self.send([self.a])
        self.d.reset(self.t, self.a)
        self.d.reset(self.t, self.c)
        rows = self.send([self.a, self.c])
        by_member = {
            r["meta"]["member"]: r["meta"]["trace"]["memory"]["changes"]
            for r in rows
            if r["kind"] == "answer"
        }
        self.assertEqual(by_member, {self.a: [], self.c: [1]})

    def test_native_memory_is_inherited_without_loading_other_settings(self):
        import os
        import threading

        config = self.root / "config.toml"
        with (
            patch.dict(os.environ, {"CODEX_HOME": str(self.root)}),
            patch.object(providers, "executable", return_value="/example/client"),
        ):
            self.assertFalse(providers.codex_memory(None))
            config.write_text(
                '[features]\nmemories=true\n[foo]\nexample="NEVERPASS"\n'
                "[memories]\nuse_memories=true\ngenerate_memories=true\n"
            )
            for sid in (None, "saved-thread"):
                cmd, _ = providers.command("gpt", "gpt-6.1-terra", "low", "body", sid, True)
                self.assertEqual(cmd[cmd.index("memories") - 1], "--enable")
                self.assertIn("memories.generate_memories=true", cmd)
                self.assertIn("memories.use_memories=true", cmd)
                self.assertEqual("--read-memories" in cmd, sid is None)
                self.assertIn("--ignore-user-config", cmd)
                self.assertNotIn("NEVERPASS", str(cmd))
                self.assertNotIn("--ephemeral", cmd)
            config.write_text("[features]\nmemories=true\n[memories]\nuse_memories=false\n")
            self.assertNotIn("--read-memories", providers.codex_memory(None))
            config.write_text("[features]\nmemories=false\n")
            self.assertFalse(providers.codex_memory(None))
            config.write_text("[invalid\n")
            self.assertFalse(providers.codex_memory(None))
            with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root)}):
                self.assertTrue(json.loads(providers.claude_settings())["autoMemoryEnabled"])
                (self.root / "settings.json").write_text('{"autoMemoryEnabled":false,"anything":"NO"}')
                self.assertEqual(
                    json.loads(providers.claude_settings()),
                    {"disableAllHooks": True, "autoMemoryEnabled": False},
                )
            with patch.object(providers.subprocess, "Popen", side_effect=InterruptedError()) as start:
                os.environ.pop("CLAUDE_CODE_DISABLE_AUTO_MEMORY", None)
                with self.assertRaises(InterruptedError):
                    providers.invoke(
                        dict(provider="claude", model="haiku", effort="low"),
                        "hi",
                        self.root,
                        threading.Event(),
                    )
                self.assertNotIn("CLAUDE_CODE_DISABLE_AUTO_MEMORY", start.call_args.kwargs["env"])
