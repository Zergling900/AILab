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
