"""Synthetic conversation navigation. Browsing must never prepare a model call."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.app import App


class Questions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = App(tmp.name, invoke=lambda *_: self.fail("no model"))
        self.addCleanup(self.app.close)
        self.d = self.app.db
        self.t = self.d.tree()[0]["id"]

    def read(self, method="questions", **params):
        return self.app.call(method, {"topic": self.t, **params})

    def batch(self, name):
        meta = {"batch": name}
        ids = [self.d.post(self.t, "我", "user", name, meta)]
        for i in range(24):
            ids.append(
                self.d.post(self.t, str(i % 8), "answer", str(i), {**meta, "round": i // 8 + 1})
            )
        return ids

    @staticmethod
    def ids(page):
        return [r["id"] for r in page.get("messages", page.get("questions"))]

    def test_prefix_only_and_two_way_cursors(self):
        prefix = "甲🙂" * 50
        ids = []
        with self.d.tx():
            for i in range(210):
                ids.append(
                    self.d.post(self.t, "我", "user", prefix + str(i), {"files": ["private"]})
                )
                self.d.post(self.t, "AI", "answer", "reply")
                self.d.post(self.t, "我", "note", "not a question")
        latest = self.read()
        self.assertEqual(self.ids(latest), ids[-80:])
        self.assertTrue(latest["more"] and latest["hasBefore"])
        self.assertFalse(latest["hasAfter"])
        self.assertEqual(latest["questions"][-1], {"id": ids[-1], "body": prefix})
        self.assertEqual(self.ids(self.read(limit=10**8)), ids[-200:])
        older = self.read(before=ids[-80], limit=150)
        self.assertEqual(self.ids(older), ids[:-80])
        self.assertTrue(older["hasAfter"])
        self.assertFalse(older["more"] or older["hasBefore"])
        newer = self.read(after=ids[19], limit=8)
        self.assertEqual(self.ids(newer), ids[20:28])
        self.assertTrue(newer["more"] and newer["hasBefore"] and newer["hasAfter"])
        self.assertEqual(self.ids(self.read(around=ids[27], limit=5)), ids[25:30])
        self.assertEqual(self.ids(self.read(around=ids[27] + 1, limit=4)), ids[26:30])
        self.assertEqual(self.ids(self.read(around=ids[-1], limit=3)), ids[-3:])
        self.assertEqual(self.ids(self.read(around=ids[0], limit=3)), ids[:3])

    def test_legacy_direct_replies_at_page_break_and_system_not_a_question(self):
        legacy = {"legacy": True, "kind": "say"}
        self.d.post(self.t, "我", "user", "已导入", {**legacy, "kind": "system"}, origin=1)
        prompt = self.d.post(self.t, "我", "user", "原问题", legacy, origin=2)
        self.d.post(self.t, "甲", "archive", "第一条", {**legacy, "refs": [2]}, origin=3)
        self.d.post(self.t, "乙", "archive", "另一条", {**legacy, "refs": [2]}, origin=4)
        for counter in range(38):
            self.d.post(self.t, "其他", "archive", str(counter), legacy, origin=counter + 5)
        self.assertEqual(self.ids(self.read()), [prompt])
        latest = self.read("messages", timeline=True)
        self.assertEqual(len(latest["messages"]), 41)
        self.assertEqual(latest["messages"][0]["id"], prompt)
        self.assertTrue(latest["hasBefore"])
        self.assertFalse(latest["hasAfter"])

    def test_imported_human_turns_keep_archive_identity(self):
        source = self.app.call(
            "import.preview", {"text": "我：求证甲\nAI：甲\n用户：求证乙\nClaude：乙"}
        )
        imported = self.app.call("import.commit", {"title": "对话", "token": source["token"]})["id"]
        self.d.link(imported, self.t, "merge")
        self.d.post(self.t, "我", "archive", "文档", {"imported": {"format": "文本"}})
        self.assertEqual([r["body"] for r in self.read()["questions"]], ["求证甲", "求证乙"])
        self.assertTrue(all(r["kind"] == "archive" for r in self.read("messages")["messages"]))
        self.assertIsNone(self.read("progress")["request"])

    def test_merged_and_referenced_records_never_expose_another_topic(self):
        other = self.d.new("merged")
        ref = self.d.post(other, "我", "user", "shared")
        hidden = self.d.post(other, "我", "user", "private")
        hidden_answer = self.d.post(other, "A", "answer", "private reply")
        self.d.reference(other, self.t, [ref])
        self.d.link(other, self.t, "merge")
        self.assertEqual(self.ids(self.read()), [ref, hidden])
        self.assertEqual(self.ids(self.read("messages", around=ref)), [ref, hidden, hidden_answer])
        self.d.link(other, None, "root")
        self.assertEqual(self.ids(self.read()), [ref])
        self.assertEqual(self.ids(self.read("messages", around=ref)), [ref])
        for method in ("questions", "messages"):
            for target in (hidden, hidden_answer, 991122):
                page = self.read(method, around=target)
                self.assertEqual(self.ids(page), [])
                self.assertFalse(page["more"] or page["hasBefore"] or page["hasAfter"])

    def test_no_questions_or_history(self):
        self.assertEqual(self.ids(self.read()), [])
        for _ in range(95):
            mid = self.d.post(self.t, "AI", "answer", "记录")
        page = self.read(around=mid)
        self.assertEqual(self.ids(page), [])
        self.assertFalse(page["hasBefore"] or page["hasAfter"])
        self.assertEqual(len(self.read("messages", around=mid)["messages"]), 40)

    def test_guide_and_older_question_keep_navigation(self):
        old = self.d.post(self.t, "我", "user", "原问题")
        guide = self.d.post(self.t, "工作台", "guide", "索引")
        new = self.d.post(self.t, "我", "user", "新问题")
        page = self.read("messages", timeline=True)
        self.assertTrue(page["archived"] and page["hasBefore"] and not page["hasAfter"])
        self.assertEqual(self.ids(page), [guide, new])
        self.assertEqual(self.ids(self.read()), [old, new])
        self.assertEqual(
            self.ids(self.read("messages", timeline=True, around=old)), [old, guide, new]
        )
        self.assertEqual(self.ids(self.read("messages", timeline=True, search=f"#{old}")), [old])
        for _ in range(38):
            self.d.post(self.t, "A", "answer", "资料")
        guide_at_edge = self.read("messages", timeline=True)
        self.assertTrue(guide_at_edge["archived"])
        self.assertEqual(self.ids(guide_at_edge)[0], guide)

    def test_timeline_includes_complete_batches_in_both_directions(self):
        turns = [self.batch(str(i)) for i in range(6)]
        flat = [mid for turn in turns for mid in turn]
        newest = self.read("messages", timeline=True)
        self.assertEqual(self.ids(newest), flat[-50:])
        self.assertFalse(newest["hasAfter"])
        self.assertTrue(newest["hasBefore"])
        middle = self.read("messages", timeline=True, before=flat[-50])
        self.assertEqual(self.ids(middle), flat[50:100])
        self.assertTrue(middle["hasBefore"] and middle["hasAfter"] and middle["more"])
        oldest = self.read("messages", timeline=True, before=flat[50])
        self.assertEqual(self.ids(oldest), flat[:50])
        self.assertFalse(oldest["more"] or oldest["hasBefore"])
        self.assertTrue(oldest["hasAfter"])
        self.assertEqual(self.read("messages", timeline=True, after=flat[49]), middle)
        future = self.read("messages", timeline=True, after=flat[99])
        self.assertEqual(self.ids(future), flat[-50:])
        self.assertFalse(future["more"] or future["hasAfter"])
        self.assertTrue(future["hasBefore"])
        self.assertEqual(self.ids(self.read("messages")), flat[-40:])
        restored = self.read("messages", timeline=True, before=flat[-1] + 1, limit=40)
        self.assertEqual(self.ids(restored), flat[-40:])
        self.assertFalse(restored["hasAfter"])

    def test_around_is_bounded_contiguous_and_includes_the_whole_target_batch(self):
        turns = [self.batch(str(i)) for i in range(5)]
        flat = [mid for turn in turns for mid in turn]
        for turn in turns:
            for target in (turn[0], turn[12], turn[-1]):
                page = self.read("messages", around=target)
                ids = self.ids(page)
                self.assertTrue(set(turn) <= set(ids))
                self.assertLessEqual(len(ids), 80)
                self.assertEqual(ids, flat[flat.index(ids[0]) : flat.index(ids[-1]) + 1])
                self.assertEqual(page["hasBefore"], ids[0] != flat[0])
                self.assertEqual(page["hasAfter"], ids[-1] != flat[-1])
        self.assertEqual(self.ids(self.read("messages", around=flat[5], limit=1)), [flat[5]])

    def test_no_merging_batches_across_topics_and_no_data_loss_for_oversized_batches(self):
        other = self.d.new("相同批次编号")
        self.d.link(other, self.t, "merge")
        batch = {"batch": "same"}
        earlier = [self.d.post(other, "A", "answer", "甲", batch) for _ in range(130)]
        later = [self.d.post(self.t, "B", "answer", "乙", batch) for _ in range(40)]
        self.assertEqual(self.ids(self.read("messages", timeline=True)), later)
        before = later[0]
        result = []
        for _ in range(4):
            page = self.read("messages", timeline=True, before=before)
            ids = self.ids(page)
            self.assertTrue(0 < len(ids) <= 80)
            result = ids + result
            if not page["hasBefore"]:
                break
            before = ids[0]
        self.assertEqual(result, earlier)

    def test_page_boundary_keeps_interleaved_replies_and_an_imported_question(self):
        child = self.d.new("同步讨论")
        self.d.link(child, self.t, "merge")
        first = self.d.post(self.t, "我", "user", "甲", {"batch": "a"})
        self.d.post(child, "我", "user", "乙", {"batch": "b"})
        self.d.post(child, "乙", "answer", "答乙", {"batch": "b"})
        self.d.post(self.t, "甲", "answer", "答甲", {"batch": "a"})
        for _ in range(37):
            self.d.post(self.t, "我", "note", "记录")
        self.assertEqual(self.ids(self.read("messages", timeline=True))[0], first)
        source = self.app.call("import.preview", {"text": "我：导入问题\nAI：答复"})
        imported = self.app.call("import.commit", {"title": "对话", "token": source["token"]})["id"]
        self.d.link(imported, self.t, "merge")
        anchor = self.read()["questions"][-1]["id"]
        for _ in range(39):
            self.d.post(self.t, "我", "note", "导入之后的记录")
        self.assertEqual(self.ids(self.read("messages", timeline=True))[0], anchor)

    def test_around_an_interleaved_turn_finds_its_request_and_reply(self):
        child = self.d.new("另一个课题")
        self.d.link(child, self.t, "merge")
        for _ in range(45):
            self.d.post(child, "我", "note", "前文")
        question = self.d.post(self.t, "我", "user", "甲", {"batch": "a"})
        # A long interleaving requires borrowing room from the opposite side
        # of the window, even though the whole exchange still fits in 80 rows.
        for _ in range(65):
            self.d.post(child, "我", "note", "同时记录")
        response = self.d.post(self.t, "甲", "answer", "答甲", {"batch": "a"})
        for _ in range(45):
            self.d.post(child, "我", "note", "后文")
        for target in (question, response):
            page = self.ids(self.read("messages", around=target))
            self.assertIn(question, page)
            self.assertIn(response, page)
            self.assertLessEqual(len(page), 80)

    def test_invalid_seek_never_falls_back_to_showing_the_latest(self):
        self.batch("seed")
        for method in ("questions", "messages"):
            for params in ({"around": 0}, {"around": True}, {"around": 1, "before": 2}):
                with self.assertRaises(ValueError):
                    self.read(method, **params)
