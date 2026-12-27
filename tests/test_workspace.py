"""Regression tests for the durable objects a researcher edits."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from ailab3 import work
from ailab3.app import App


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = App(self.root / "state")
        self.d = self.app.db
        self.addCleanup(self.app.close)
        self.t = self.d.tree()[0]["id"]
        self.room = self.d.room(self.t)
        self.mid = self.d.post(self.t, "A", "answer", "原始记录")

    def call(self, method, **opts):
        return self.app.call(method, {"topic": self.t, **opts})

    def test_guide_bounds_routine_history_without_hiding_the_archive(self):
        d, tid = self.d, self.t
        d.post(tid, "我", "user", "旧要求")
        child = d.new("旧记录", tid)
        d.link(child, tid, "merge")
        src = d.post(child, "旧记录", "archive", "specimen-172")
        g = d.post(tid, "导航", "guide", f"[复核路径](#{src})")
        view = self.call("messages", timeline=True)
        self.assertEqual([x["id"] for x in view["messages"]], [g])
        self.assertTrue(view["more"] and view["archived"])
        self.assertEqual(self.call("messages", timeline=True, before=g)["messages"][-1]["id"], src)
        self.assertEqual(
            self.call("messages", timeline=True, search="specimen")["messages"][0]["id"], src
        )
        self.assertEqual(self.call("progress")["guide"], g)
        self.assertIsNone(self.call("progress")["request"])
        m = d.members(tid)[0]
        plain = d.context(tid, "继续", m)
        self.assertIn("复核路径", plain)
        self.assertNotIn("specimen-172", plain)
        self.assertIn("specimen-172", d.context(tid, f"#{src}", m))
        req = d.post(tid, "我", "user", "新要求", {"batch": "b"})
        self.assertEqual(self.call("progress")["request"]["id"], req)
        self.assertEqual([x["id"] for x in self.call("messages", timeline=True)["messages"]], [g, req])
        d.link(child, None, "root")
        self.assertFalse(self.call("messages", search=f"#{src}")["messages"])

    def test_deep_file_location_never_follows_a_link_or_opens_binary(self):
        path = "a/b/c/d/e/f/g/h/figure.pdf"
        pdf = self.room / path
        pdf.parent.mkdir(parents=True)
        pdf.write_bytes(b"%PDF")
        self.assertIn(path, [x["path"] for x in self.call("files")])
        with patch("ailab3.app.sys.platform", "darwin"), patch("ailab3.app.subprocess.Popen") as run:
            self.call("file.locate", path=path)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-R", str(pdf)])
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(pdf.parent), str(self.room / "folder"))
            os.link(pdf, self.room / "link")
        else:
            (self.room / "link").symlink_to(pdf)
            (self.room / "folder").symlink_to(pdf.parent)
        for p in ("link", "folder/figure.pdf", "../figure.pdf", "a"):
            with self.assertRaises((ValueError, OSError)):
                work.locate(self.room, p)

    def test_progress_only_pairs_current_local_request_and_its_result(self):
        view = self.call("progress")
        self.assertIsNone(view["request"])
        self.assertEqual(view["replies"], [])
        post = self.d.post
        req = post(self.t, "我", "user", "查找" * 5000, {"batch": "new", "lead": "a"})
        post(self.t, "私人", "note", "不应读取", {"batch": "new"})
        post(self.t, "乙", "answer", "仅供核对", {"part": "advice", "batch": "new"})
        post(self.t, "甲", "answer", "不同批次", {"part": "lead", "batch": "old"})
        other = self.d.new("合并")
        self.d.link(other, self.t, "merge")
        post(other, "我", "user", "其他课题", {"batch": "new"})
        post(other, "甲", "answer", "不能串题", {"part": "lead", "batch": "new"})
        view = self.call("progress")
        self.assertEqual(view["request"]["id"], req)
        self.assertEqual(len(view["request"]["body"]), 221)
        self.assertEqual(view["replies"], [])
        reply = post(self.t, "甲", "answer", "结果" * 4000, {"part": "lead", "batch": "new"})
        failed = post(self.t, "工作台", "notice", "已停止", {"batch": "new"})
        view = self.call("progress")
        self.assertEqual([r["id"] for r in view["replies"]], [failed, reply])
        self.assertEqual(len(view["replies"][1]["body"]), 221)
        post(self.t, "我", "user", "还有问题", {"batch": "next"})
        self.assertEqual(self.call("progress")["replies"], [])
        self.assertFalse(self.d.tasks(self.t))
        self.assertFalse(self.d.usage())

    def test_progress_honors_record_versions_and_shows_each_latest_reply(self):
        self.d.post(self.t, "我", "user", "讨论", {"batch": "group"})
        for author in ("甲", "乙", "甲"):
            self.d.post(self.t, author, "answer", author, {"batch": "group", "member": author})
        old = self.call("knowledge.add", category="risk", body="旧异议")
        risk = self.call("knowledge.add", category="risk", body="新异议", previous=old)
        decision = self.call("knowledge.add", category="decision", body="结论", sources=[self.mid])
        self.call("knowledge.add", category="question", body="另一个问题")
        view = self.call("progress")
        self.assertEqual([r["author"] for r in view["replies"]], ["甲", "乙"])
        self.assertEqual([c["id"] for c in view["records"]], [decision, risk])
        self.assertEqual(view["records"][0]["sources"], [self.mid])
        self.call("knowledge.retire", id=risk)
        self.assertEqual([c["id"] for c in self.call("progress")["records"]], [decision])

    def test_changed_after_proposal(self):
        name = "src/a.txt"
        base = self.call("file.write", path=name, text="one", hash="absent")
        prepared = work.prepare(
            self.d, self.t, {"op": "write", "path": name, "text": "two"}, {name: base}
        )
        key = work.queue(self.d, self.t, self.mid, prepared)
        self.assertFalse(self.call("action", key=key)["conflict"])
        digest = self.call("file.write", path=name, text="three", hash=base)
        self.assertTrue(self.call("action", key=key)["conflict"])
        with self.assertRaisesRegex(ValueError, "已经变化"):
            self.call("decide", key=key, accept=True)
        self.assertEqual(self.call("action", key=key)["status"], "pending")
        self.assertEqual(self.call("decide", key=key, accept=False), "已拒绝")
        with self.assertRaises(ValueError):
            self.call("decide", key=key, accept=True)
        data = self.call("file.read", path=name)
        self.assertEqual(data["text"], "three")
        self.assertEqual(data["hash"], digest)
        self.assertEqual(len(data["versions"]), 1)
        self.assertEqual(self.call("file.version", path=name, id=data["versions"][0]["id"]), "one")

    def test_unreadable_destination_still_allows_rejection(self):
        name = "draft.txt"
        key = work.queue(
            self.d,
            self.t,
            self.mid,
            work.prepare(self.d, self.t, {"op": "write", "path": name, "text": "proposed"}, {}),
        )
        (self.room / name).write_bytes(b"\x00unchanged")
        detail = self.call("action", key=key)
        self.assertTrue(detail["conflict"])
        self.assertIsNone(detail["before"])
        with self.assertRaisesRegex(ValueError, "变化"):
            self.call("decide", key=key, accept=True)
        self.assertEqual(self.call("decide", key=key, accept=False), "已拒绝")
        self.assertEqual((self.room / name).read_bytes(), b"\x00unchanged")

    def test_archive_roundtrip_including_existing_plain_versions(self):
        path = "run.sh"
        content = "#!/bin/sh\n" + "# 测量条件 1.2345\n" * 3000
        base = self.call("file.write", path=path, text=content, hash="absent")
        (self.room / path).chmod(0o700)
        self.call("file.write", path=path, text="updated", hash=base)
        if os.name == "posix":
            self.assertTrue((self.room / path).stat().st_mode & 0o100)
        row = self.d.one("SELECT id,content,sha FROM file_versions WHERE topic=?", self.t)
        self.assertIsInstance(row["content"], bytes)
        self.assertLess(len(row["content"]), len(content.encode()) // 10)
        self.assertEqual(self.call("file.version", path=path, id=row["id"]), content)
        self.assertEqual(work.read_version({"content": content, "sha": base}), content)
        with self.assertRaisesRegex(ValueError, "校验"):
            work.read_version({**row, "sha": "bad"})
        self.assertEqual((self.room / path).read_text(), "updated")

    def test_paged_topics_fetch_panels_only_on_request(self):
        src = self.d.new("子课题")
        self.d.link(src, self.t, "merge")
        from ailab3.knowledge import add

        evidence = add(self.d, self.t, "evidence", "准确度", [self.mid])
        with self.d.tx():
            for n in range(205):
                tid = src if n % 2 else self.t
                self.d.add_task(tid, str(n), state="done" if n == 1 else "open")
                add(self.d, tid, "question", "问题" + str(n), [])
        view = self.call("topic", compact=True)
        self.assertNotIn("tasks", view)
        self.assertNotIn("cards", view)
        self.assertEqual([x["id"] for x in self.call("knowledge.list", category="evidence")], [evidence])
        for method, count in (("task.list", 204), ("knowledge.list", 206)):
            seen = []
            while True:
                page = self.call(method, limit=48, before=seen[-1] if seen else None)
                if not page:
                    break
                self.assertLessEqual(len(page), 48)
                seen.extend(item["id"] for item in page)
            self.assertEqual(len(seen), count)
            self.assertEqual(seen, sorted(set(seen), reverse=True))

    def test_two_fields_have_independent_guards(self):
        ops = [
            {"op": "rename", "title": "验证"},
            {"op": "focus", "text": "精度"},
            {"op": "rename", "title": "另一个标题"},
        ]
        keys = [work.queue(self.d, self.t, self.mid, work.prepare(self.d, self.t, op, {})) for op in ops]
        for key in keys[:2]:
            self.call("decide", key=key, accept=True)
        self.assertEqual(self.d.topic(self.t)["title"], "验证")
        self.assertEqual(self.d.topic(self.t)["focus"], "精度")
        with self.assertRaisesRegex(ValueError, "课题已经变动"):
            self.call("decide", key=keys[-1], accept=True)

    def test_no_implicit_overwrite(self):
        (self.room / "note.md").write_text("old")
        for files in ({}, {"note.md": "wrong"}):
            with self.assertRaises(ValueError):
                work.prepare(self.d, self.t, {"op": "write", "path": "note.md", "text": "new"}, files)
        with self.assertRaises(ValueError):
            self.call("file.write", path="note.md", text=" ", hash=work.digest("old"))
        self.assertEqual((self.room / "note.md").read_text(), "old")

    def test_paths_and_links(self):
        outside = self.root / "elsewhere"
        outside.write_text("private")
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(self.root), str(self.room / "dir"))
            os.link(outside, self.room / "alias")
        else:
            (self.room / "alias").symlink_to(outside)
            (self.room / "dir").symlink_to(self.root)
        os.link(outside, self.room / "linked")
        for name in (
            "../arg",
            "/tmp/foo",
            ".ssh/config",
            "a/../b",
            "\\abs",
            "alias",
            "dir/elsewhere",
            "linked",
        ):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                self.call("file.write", path=name, text="changed", hash=work.digest("private"))
        self.assertEqual(outside.read_text(), "private")
        self.assertFalse((self.root / "arg").exists())

    def test_import_matching_basenames(self):
        paths = []
        for word in ("a", "b", "c"):
            src = self.root / word / "sample.txt"
            src.parent.mkdir()
            src.write_text(word)
            paths.append(str(src))
        items = self.call("files.import", paths=paths)
        self.assertEqual([(self.room / r["path"]).read_text() for r in items], ["a", "b", "c"])
        self.assertTrue(all(Path(x).exists() for x in paths))

    def test_merge_split_reversible(self):
        child = self.d.split(self.t, [self.mid], "子课题")
        nested = self.d.new("二级")
        self.d.link(nested, child, "merge")
        hidden = self.d.post(nested, "B", "user", "特有记录")
        self.d.add_task(child, "核对")
        (self.d.room(child) / "x").write_text("y")
        with self.assertRaises(ValueError):
            self.d.visible(self.t, hidden)
        self.d.link(child, self.t, "merge")
        self.assertEqual(self.d.visible(self.t, hidden)["body"], "特有记录")
        self.assertEqual([x["title"] for x in self.d.tasks(self.t)], ["核对"])
        self.assertEqual(len(self.d.page(self.t)["messages"]), 2)
        self.assertFalse((self.room / "x").exists())
        with self.assertRaises(ValueError):
            self.d.link(self.t, nested, "branch")
        self.d.pin(self.t, hidden, True)
        self.d.link(child, None, "root")
        with self.assertRaises(ValueError):
            self.d.visible(self.t, hidden)
        self.assertFalse(self.d.tasks(self.t))
        self.assertEqual((self.d.room(child) / "x").read_text(), "y")
        self.assertEqual(self.d.visible(child, self.mid)["body"], "原始记录")
        self.assertNotIn("特有记录", self.d.context(self.t, "?", {"name": "C"}))
        self.assertFalse(self.d.summary(self.t)["pins"])

    def test_failure_rolls_back_split(self):
        with self.assertRaises(ValueError):
            self.d.split(self.t, [self.mid, 4321], "坏引用")
        self.assertEqual(len(self.d.tree()), 1)
        self.assertFalse(self.d.all("SELECT * FROM refs"))

    def test_web_link_only(self):
        with patch.object(self.app, "reveal") as reveal:
            for bad in [
                "file:///tmp/data",
                "javascript:a",
                "help:open",
                "http:////",
                "https://user@example.org",
                "https://a\nb",
            ]:
                with self.assertRaises(ValueError):
                    self.call("web.open", url=bad)
            reveal.assert_not_called()
            self.call("web.open", url="https://example.org/")
            reveal.assert_called_once_with("https://example.org/")

    def test_knowledge_versions(self):
        with self.assertRaises(ValueError):
            self.call("knowledge.add", category="evidence", body="no citation")
        old = self.call("knowledge.add", category="hypothesis", body="猜想", sources=[self.mid])
        with self.assertRaises(ValueError):
            self.call("knowledge.add", category="evidence", body=" ", sources=[self.mid], previous=old)
        self.assertEqual(self.call("knowledge.list")[0]["id"], old)
        current = self.call(
            "knowledge.add", category="evidence", body="修订", sources=[self.mid], previous=old
        )
        self.assertEqual(self.call("knowledge.list", active=False)[0]["body"], "猜想")
        self.assertEqual(self.call("knowledge.list")[0]["previous"], old)
        with self.assertRaises(ValueError):
            self.call("knowledge.add", category="risk", body="并发", previous=old)
        context = self.d.context(self.t, "修订", {"name": "C"})
        self.assertIn(f"K{current} 证据 #{self.mid} 修订", context)
        self.assertNotIn("猜想", context)
        self.call("knowledge.retire", id=current)
        self.assertFalse(self.d.summary(self.t)["cards"])
