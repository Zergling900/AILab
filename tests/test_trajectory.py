"""The companion is opt-in. No test launches a real viewer or reads user data."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import scope


class Companion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "trajectory.json"
        self.app = self.root / ("Viewer tool.app" if sys.platform == "darwin" else "Viewer tool.exe")
        if sys.platform == "darwin":
            self.app.mkdir()
            (self.app / "Contents").mkdir()
            (self.app / "Contents/Info.plist").write_text("example")
        else:
            self.app.touch(mode=0o700)
        self.plugin = dict(version=1, label=" Viewer ", application=str(self.app))
        self.file = self.root / "data file.xyz"
        self.file.write_text("1\nTest\nB 1 2 3\n", encoding="utf-8")
        self.which = {"path": self.file.name}
        self.enterContext(patch.object(scope, "manifest", return_value=self.manifest))

    def write(self, spec):
        self.manifest.write_text(json.dumps(spec), encoding="utf-8")
        self.manifest.chmod(0o600)

    def test_default_has_no_companion_and_preview_is_independent(self):
        with patch.dict(os.environ, {"AISCOPE_APP": str(self.app), "AISCOPE_FASTCORE": sys.executable}):
            self.assertIsNone(scope.companion())
            self.assertIsNone(scope.parser())
            self.assertIsNone(scope.samples())
            self.assertIsNone(scope.catalogue(self.root)["companion"])
            with self.assertRaises(ValueError):
                scope.view(self.root, self.which, native=True)
            self.assertEqual(scope.view(self.root, self.which)["atoms"][0], [5, 1, 2, 3])
            self.file.write_text("1\nBad\nB nan 3 4\n")
            with self.assertRaises(ValueError):
                scope.view(self.root, self.which)

    def test_local_config_and_literal_launch(self):
        self.write({**self.plugin, "parser": "untrusted", "samples": str(self.root)})
        self.assertIsNone(scope.parser())
        self.assertEqual(scope.samples(), self.root)
        self.assertEqual(scope.companion(), "Viewer")
        with (
            patch.object(scope.subprocess, "run") as run,
            patch.object(scope.subprocess, "Popen") as popen,
        ):
            self.assertTrue(scope.view(self.root, self.which, native=True))
            launch = run if sys.platform == "darwin" else popen
            self.assertEqual(launch.call_args.args[0][-2:], [str(self.app), str(self.file)])
            self.assertFalse(launch.call_args.kwargs.get("shell"))

    def test_invalid_specs_fail_closed(self):
        for override in (
            {"args": "--version"},
            {"label": "\0"},
            {"version": True},
            {"label": " "},
            {"application": "relative/tool.exe"},
            {"version": 3},
        ):
            self.write({**self.plugin, **override})
            self.assertIsNone(scope.companion())
        self.manifest.write_bytes(b"{" * 9000)
        self.assertIsNone(scope.companion())
        if os.name != "nt":
            self.write(self.plugin)
            self.manifest.chmod(0o666)
            self.assertIsNone(scope.companion())
