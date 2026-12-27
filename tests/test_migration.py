import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3.store import Store
from ailab3 import legacy, plugins


class Migration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.s = Store(self.root / "new")
        self.addCleanup(self.s.close)
        self.source = self.root / "original"
        self.make("A", self.source)
        self.make("B", self.source / "Sub" / "B")
        self.f = self.source / ".ailab2" / "records" / "000001.json"

    def make(self, title, path):
        meta = path / ".ailab2"
        records = meta / "records"
        records.mkdir(parents=True)
        (meta / "group.json").write_text(
            json.dumps(
                {
                    "id": title,
                    "title": title,
                    "members": [{"id": "m", "name": "Astra", "session": "never-copy-this"}],
                }
            )
        )
        (meta / "state.json").write_text("never-copy-this")
        (path / "Agent.md").write_text("never-copy-this")
        (path / "Map").mkdir()
        (path / "Map" / "old.md").write_text("never-copy-this")
        for n, op in [
            (1, "open"),
            (2, "claim"),
            (3, "report"),
            (4, "reject"),
            (5, "question" if title == "B" else "reject"),
        ]:
            row = {
                "n": n,
                "at": 1765200000 + n,
                "vol": 1,
                "kind": "say",
                "author": "m",
                "body": title + f" 原文 {n}",
                "title": "验收",
                "task": "T1076",
                "op": op,
                "refs": [1] if n > 1 else [],
            }
            (records / f"{n:06d}.json").write_text(json.dumps(row))

    def fingerprint(self):
        return {
            f.relative_to(self.source): (
                hashlib.sha256(f.read_bytes()).hexdigest(),
                f.stat().st_mtime_ns,
            )
            for f in self.source.rglob("*")
            if f.is_file()
        }

    def test_preview_import_roundtrip(self):
        before = self.fingerprint()
        out = legacy.scan(self.s, self.source)
        self.assertEqual([r["records"] for r in out["topics"]], [5, 5])
        self.assertEqual(len(self.s.tree()), 1)
        self.assertEqual(self.fingerprint(), before)
        r = legacy.import_legacy(self.s, self.source, out["fingerprint"])
        t = r["id"]
        child = next(x["id"] for x in self.s.tree() if x["parent"] == t)
        self.assertEqual(self.s.page(t)["messages"][0]["author"], "Astra")
        self.assertEqual(self.s.page(t)["messages"][-1]["meta"]["refs"], [1])
        self.assertEqual(self.s.tasks(t)[0]["state"], "rejected")
        self.assertEqual(self.s.tasks(child)[0]["state"], "asking")
        self.assertIn("T1076", self.s.tasks(t)[0]["title"])
        self.assertEqual(self.s.page(t)["messages"][0]["origin"], 1)
        self.assertFalse(self.s.all("SELECT * FROM sessions"))
        self.assertFalse(self.s.all("SELECT * FROM calls"))
        self.assertNotIn("never-copy-this", "\n".join(self.s.c.iterdump()))
        self.assertEqual(self.fingerprint(), before)
        for i in range(50):
            self.s.post(t, "我", "user", "补充")
        text = self.s.context(t, "核对 [001]", {"name": "R"})
        self.assertIn("A 原文 1", text)
        self.assertNotIn("B 原文 1", text)
        self.assertIn(t, [row["existing"] for row in legacy.scan(self.s, self.source)["topics"]])
        with self.assertRaises(ValueError):
            legacy.import_legacy(self.s, self.source, out["fingerprint"])
        self.assertEqual(len(self.s.tree()), 3)

    def test_new_data_after_preview_rolls_back_all(self):
        scan = legacy.scan(self.s, self.source)
        self.f.write_text(self.f.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "预览"):
            legacy.import_legacy(self.s, self.source, scan["fingerprint"])
        self.assertEqual(len(self.s.tree()), 1)
        self.assertFalse(self.s.all("SELECT * FROM messages"))
        self.assertFalse(self.s.all("SELECT * FROM tasks"))
        self.assertFalse(list((self.s.spaces).iterdir()))

    def test_invalid_subproject_rolls_back(self):
        scan = legacy.scan(self.s, self.source)
        (self.source / "Sub" / "B" / ".ailab2/records/000004.json").write_text("broken")
        with self.assertRaises(ValueError):
            legacy.import_legacy(self.s, self.source, scan["fingerprint"])
        self.assertEqual(len(self.s.tree()), 1)
        self.assertFalse(self.s.all("SELECT * FROM messages"))

    def test_symlink_source_rejected(self):
        link = self.root / "alias"
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(self.source), str(link))
        else:
            link.symlink_to(self.source)
        with self.assertRaises(ValueError):
            legacy.scan(self.s, link)

    def test_duplicate_number(self):
        self.f.with_name("other.json").write_bytes(self.f.read_bytes())
        with self.assertRaisesRegex(ValueError, "重复"):
            legacy.scan(self.s, self.source)


class Extensions(unittest.TestCase):
    def test_extension_schema(self):
        manifest = plugins.inspect_file(
            str(Path(__file__).resolve().parents[1] / "plugins" / "verification.json")
        )
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            plugins.install(path, manifest)
            self.assertEqual(plugins.discover(path), [manifest])
            for extra in [
                {"api": 2},
                {"run": "arbitrary"},
                {"id": "../other"},
                {"entries": [{"label": "X", "kind": "shell", "text": "x"}]},
            ]:
                with self.assertRaises(ValueError):
                    plugins.install(path, {**manifest, **extra})
            updated = {**manifest, "version": "1.2"}
            plugins.install(path, updated)
            self.assertEqual(plugins.discover(path), [updated])
            (path / "plugins" / "fault.json").write_text("{")
            found = plugins.discover(path)
            self.assertIn(updated, found)
            self.assertEqual(len([x for x in found if "error" in x]), 1)
