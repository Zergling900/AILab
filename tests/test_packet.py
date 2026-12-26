"""Exercise what reaches a model, including negative assertions on isolation."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.app import App
from ailab3 import knowledge


class PacketTest(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        app = App(Path(base.name) / "state")
        self.addCleanup(app.close)
        self.d = app.db
        self.t = self.d.tree()[0]["id"]
        self.trace = {}

    def pack(self, q, session=None, current=None):
        return self.d.context(self.t, q, {"id": "A", "current": current}, session, self.trace)

    def fill(self, n=90):
        with self.d.tx():
            for j in range(n):
                self.d.post(self.t, "我", "user", f"背景 {j} " + "水" * 318)

    def test_number_budget_and_request(self):
        one = self.d.post(self.t, "我", "user", "原始强度 6.7" + "形" * 5000)
        two = self.d.post(self.t, "B", "answer", "标准差未知")
        self.fill()
        current = self.d.post(self.t, "我", "user", "同一请求不放入资料")
        self.d.set_pref("context", 3000)
        data = self.pack(
            f"请核对#{one}与#{two}，参考#{one}，找不到#1234522，a[123]、x#4不是引用",
            current=current,
        )
        self.assertLessEqual(len(data), 3000)
        self.assertIn("原始强度 6.7", data)
        self.assertIn("标准差未知", data)
        self.assertNotIn("同一请求", data)
        self.assertEqual(self.trace["request"], current)
        self.assertEqual(self.trace["messages"][:2], [one, two])
        self.assertEqual(self.trace["messages"].count(one), 1)
        self.assertEqual(self.trace["clipped"][0], one)
        self.assertEqual(self.trace["missing"], ["#1234522"])

    def test_scoped_recall_skips_unrelated_history(self):
        one = self.d.post(self.t, "A", "answer", "校准值 3.4")
        self.fill()
        focused = self.pack(f"引用#{one}说明")
        self.assertIn("校准值 3.4", focused)
        self.assertIn("背景 89", focused)
        self.assertNotIn("背景 85", focused)
        self.assertLessEqual(len(self.trace["messages"]), 5)
        broad = self.pack("回顾近期进展")
        self.assertIn("背景 85", broad)
        self.assertLess(len(focused), len(broad) // 3)

    def test_legacy_id_and_current_id_are_different(self):
        self.t = self.d.new("旧项目", legacy="legacy-hash")
        mid = self.d.post(self.t, "D", "archive", "仪器条件", origin=104)
        self.fill()
        self.assertNotIn("仪器条件", self.pack("x[104] [10]"))
        self.assertIn("仪器条件", self.pack("依据[104]，缺[105]"))
        self.assertIn(mid, self.trace["messages"])
        self.assertEqual(self.trace["missing"], ["[105]"])

    def test_rare_exact_match_in_large_text_and_private_note(self):
        if not self.d.fts:
            self.skipTest("requires SQLite trigram")
        mid = self.d.post(self.t, "A", "answer", "旧" * 4200 + "LN-2076 对照未变" + "尾" * 5000)
        private = self.d.post(self.t, "我", "note", "LN-2076 仅自己看")
        other = self.d.new("其他课题")
        self.d.post(other, "我", "user", "LN-2076 独立内容")
        self.fill()
        data = self.pack("再看 LN-2076")
        self.assertIn("对照未变", data)
        self.assertNotIn("仅自己看", data)
        self.assertNotIn("独立内容", data)
        self.assertIn(mid, self.trace["clipped"])
        self.assertIn("仅自己看", self.pack(f"请看#{private}"))
        self.d.pin(self.t, private, True)
        self.assertIn("仅自己看", self.pack("普通提问"))
        self.d.pin(self.t, private, False)
        self.assertNotIn("仅自己看", self.pack("再看「LN-2076」"))

    def test_explicit_card_survives_retirement_without_becoming_current(self):
        first = knowledge.add(self.d, self.t, "hypothesis", "旧假设", [])
        current = knowledge.add(self.d, self.t, "risk", "反例尚存", [], previous=first)
        self.assertNotIn("旧假设", self.pack("目前情况"))
        self.assertEqual(self.trace["cards"], [current])
        self.assertIn("已归档", self.pack(f"复查K{first}和K99"))
        self.assertEqual(self.trace["cards"][0], first)
        self.assertEqual(self.trace["missing"], ["K99"])

    def test_two_quoted_older_cards(self):
        a = knowledge.add(self.d, self.t, "question", "最早的校准条件", [])
        b = knowledge.add(self.d, self.t, "risk", "第二个独立测量", [])
        for j in range(70):
            knowledge.add(self.d, self.t, "hypothesis", "普通条目" + str(j), [])
        data = self.pack("查「校准条件」和“独立测量”")
        self.assertIn("最早的校准条件", data)
        self.assertIn("第二个独立测量", data)
        self.assertEqual(set(self.trace["cards"][:2]), {a, b})
        self.assertLessEqual(len(self.trace["cards"]), 7)

    def test_unmerge_removes_implicit_grants(self):
        t2 = self.d.new("独立实验")
        mid = self.d.post(t2, "A", "archive", "实验原始数据")
        kid = knowledge.add(self.d, t2, "evidence", "子课题独有证据", [mid])
        self.d.link(t2, self.t, "merge")
        self.d.pin(self.t, mid, True)
        frozen = self.d.scope(self.t)[1]
        self.assertIn("实验原始数据", self.pack("当前事项"))
        self.assertIn(kid, self.trace["cards"])
        self.d.link(t2, None, "root")
        self.assertNotEqual(frozen, self.d.scope(self.t)[1])
        data = self.pack(f"核对#{mid}与K{kid}及「实验原始数据」")
        self.assertNotIn("实验原始数据", data)
        self.assertNotIn("子课题独有证据", data)
        self.assertEqual(self.d.pins(self.t, 10, 100), [])
        self.assertEqual(set(self.trace["missing"]), {f"#{mid}", f"K{kid}"})

    def test_resume_includes_only_new_peers_and_explicit_old_content(self):
        prev = self.d.post(self.t, "B", "answer", "旧对话")
        note = self.d.post(self.t, "我", "note", "课题私人想法")
        self.d.post(self.t, "A", "answer", "自己已知", {"member": "A"})
        peer = self.d.post(self.t, "B", "answer", "新增反例", {"member": "B"})
        data = self.pack("继续", {"last": prev})
        self.assertIn("新增反例", data)
        self.assertEqual(self.trace["messages"], [peer])
        data = self.pack(f"请核查#{prev}", {"last": prev})
        self.assertIn("旧对话", data)
        self.assertNotIn(note, self.trace["messages"])

    def test_exact_search_punctuation_and_page_cursors(self):
        ids = [
            self.d.post(self.t, "D", "answer", 'literal %_" quotes 质谱分析 ' + str(i))
            for i in range(14)
        ]
        self.d.post(self.t, "D", "answer", 'similar ab" result')
        for term in ['%_"', "质谱分析", "TERAL", "%_", '" q']:
            with self.subTest(term=term):
                first = self.d.page(self.t, search=term, limit=5)
                self.assertTrue(first["more"])
                self.assertEqual([x["id"] for x in first["messages"]], ids[-5:])
                earlier = self.d.page(self.t, before=ids[-5], search=term, limit=5)
                self.assertEqual([x["id"] for x in earlier["messages"]], ids[-10:-5])
                later = self.d.page(self.t, after=ids[-6], search=term, limit=5)
                self.assertEqual([x["id"] for x in later["messages"]], ids[-5:])
                self.assertFalse(later["more"])

    def test_sqlite_without_fts_still_resolves_records(self):
        self.d.fts = False
        one = self.d.post(self.t, "我", "user", "原文可直接查")
        self.fill()
        self.assertEqual(self.d.page(self.t, search="原文可直接查")["messages"][0]["id"], one)
        self.assertIn("原文可直接查", self.pack(f"请查#{one}"))

    def test_number_and_keyword_search_the_same_source_instead_of_a_newer_document(self):
        for length in (3600, 6000, 12000):
            for offset in (0, length // 2, length - 20):
                with self.subTest(length=length, offset=offset):
                    content = "原" * offset + "粒子校验项 ALPHA-7" + "末" * (length - offset - 13)
                    row = self.d.post(self.t, "甲", "archive", content)
                    other = self.d.post(self.t, "乙", "archive", "粒子校验项 BETA-8")
                    packet = self.pack(f"请提取 #{row} 中「粒子校验项」的值")
                    self.assertIn("ALPHA-7", packet)
                    self.assertNotIn("BETA-8", packet)
                    self.assertEqual(self.trace["messages"], [row])
                    self.assertNotIn(other, self.trace["messages"])
                    self.assertEqual(self.trace["clipped"], [row])
                    self.assertLessEqual(len(packet), 3600)
                    self.assertEqual(self.d.visible(self.t, row)["body"], content)

    def test_two_anchors_without_fts_and_no_fallback_for_missing_source(self):
        self.d.fts = False
        self.d.set_pref("context", 3000)
        a = self.d.post(
            self.t,
            "甲",
            "archive",
            "始" * 3400 + "峰值复核 7.362" + "中" * 5900 + "入射条件 27.5" + "末" * 4000,
        )
        b = self.d.post(self.t, "乙", "archive", "其他条件 偷换为37.8")
        self.d.pin(self.t, b, True)
        data = self.pack(f"请查 #{a} 里的「峰值复核」和「入射条件」")
        self.assertIn("7.362", data)
        self.assertIn("27.5", data)
        self.assertLessEqual(len(data), 3000)
        for n in (a, 9099):
            data = self.pack(f"请查 #{n} 里的「其他条件」")
            self.assertNotIn("37.8", data)
            self.assertNotIn(b, self.trace["messages"])
        self.assertIn("#9099", self.trace["missing"])
