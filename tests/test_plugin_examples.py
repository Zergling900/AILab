"""Exercise the documented API using the real installer in a new, empty lab."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_plugin import verify
from ailab3.app import App

SAMPLE = ROOT / "plugins/studio.evidence.json"
MANIFEST = json.loads(SAMPLE.read_text(encoding="utf-8"))


class PluginExampleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def test_tutorial_matches_file_and_installs_only_on_confirmation(self):
        guide = (ROOT / "docs/PLUGINS.md").read_text(encoding="utf-8")
        self.assertIn("```json\n" + SAMPLE.read_text(encoding="utf-8") + "```", guide)
        self.assertEqual([e["kind"] for e in MANIFEST["entries"]], ["panel", "prompt", "note", "task"])
        for file in (ROOT / "plugins").glob("*.json"):
            self.assertEqual(verify(file)["id"], file.stem)
        home = self.base / "独立工作台"
        for step in ("preview", "install", "update", "reopen"):
            app = App(home, invoke=lambda *_: self.fail("No model"))
            try:
                item = app.call("plugin.preview", {"path": str(SAMPLE)})
                self.assertEqual(item, MANIFEST)
                if step in ("install", "update"):
                    if step == "update":
                        item["version"] = "1.1.0"
                    app.call("plugin.install", {"manifest": item})
                items = app.call("bootstrap")["plugins"]
                if step == "preview":
                    self.assertEqual(items, [])
                elif step == "install":
                    self.assertEqual(items, [MANIFEST])
                else:
                    self.assertEqual(items, [{**MANIFEST, "version": "1.1.0"}])
                self.assertFalse(app.call("usage"))
            finally:
                app.close()

    def test_author_checker_catches_nonportable_or_ambiguous_files(self):
        path = self.base / "核对 1.json"
        body = SAMPLE.read_text(encoding="utf-8")
        for bad in [
            body.replace('"api": 1', '"api": 1, "api": 1'),
            body.replace('"api": 1', '"api": true'),
            body.replace("studio.evidence", "aux.evidence"),
            body.replace("studio.evidence", "studio."),
            body.replace("studio.evidence", " studio.evidence "),
            json.dumps({"schema": "adatom.theme.v1"}),
            "[",
        ]:
            path.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                verify(path)

    def test_offline_tool_refuses_commands_and_oversized_tasks(self):
        path = self.base / "无效.json"
        for changed in [{"kind": "shell"}, {"command": "run"}, {"text": "一" * 241}]:
            item = deepcopy(MANIFEST)
            item["entries"][-1].update(changed)
            path.write_text(json.dumps(item), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify(path)
        for file, code in ((SAMPLE, 0), (path, 1)):
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "scripts/check_plugin.py"), str(file)],
                cwd=self.base,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertEqual(list(self.base.iterdir()), [path])
