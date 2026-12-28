"""Cross-platform contracts. Only Windows runners exercise real NTFS / ConPTY."""

import base64
import os
import queue
import sys
import tempfile
import threading
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT / "scripts")]
from ailab3 import host, providers, readers, win_terminal, work
from ailab3.app import App
from check_imports import pdf_fixture


class Portable(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="工作台 空格-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()

    def test_workspace_selection(self):
        with (
            patch.object(host, "WINDOWS", True),
            patch.dict(os.environ, {"LOCALAPPDATA": str(self.path)}, clear=True),
        ):
            self.assertEqual(host.data_home(), self.path / "AILab3")
            os.environ["AILAB3_HOME"] = str(self.path / "试验")
            self.assertEqual(host.data_home(), self.path / "试验")

    def test_display_rename_keeps_the_existing_mac_workspace(self):
        support = self.path / "Library/Application Support"
        legacy, desktop = support / "AILab", support / "AILab3"
        legacy.mkdir(parents=True)
        (legacy / "settings.json").write_bytes(b"unrelated legacy settings")
        with (
            patch.object(host, "WINDOWS", False),
            patch.object(host.sys, "platform", "darwin"),
            patch.object(host.Path, "home", return_value=self.path),
            patch.dict(os.environ, {"AILAB_HOME": str(legacy)}, clear=True),
        ):
            self.assertEqual(host.data_home(), desktop)
            app = App(desktop)
            try:
                expected = app.db.new("旧版项目")
            finally:
                app.close()
            app = App(host.data_home())
            try:
                self.assertIn(expected, [t["id"] for t in app.db.tree()])
                self.assertFalse((legacy / "desk.sqlite3").exists())
                self.assertEqual((legacy / "settings.json").read_bytes(), b"unrelated legacy settings")
            finally:
                app.close()

    def test_agy_finds_new_checkout_then_previous_location(self):
        old = self.path / "Desktop/AILab3/.local/antigravity/agy"
        new = self.path / "Desktop/AILab/.local/antigravity/agy"
        paths = {old}
        # Mock discovery only. Never execute a binary or resolve a real user's tools.
        with (
            patch.object(host, "WINDOWS", False),
            patch.object(providers, "HOME", self.path),
            patch.object(providers.shutil, "which", return_value=None),
            patch.dict(os.environ, {}, clear=True),
            patch.object(Path, "is_file", lambda p: p in paths),
            patch.object(providers.os, "access", return_value=True),
        ):
            self.assertEqual(providers.executable("gemini"), str(old))
            paths.add(new)
            self.assertEqual(providers.executable("gemini"), str(new))

    def test_unicode_file_and_restart(self):
        topic_path = "结果/第一批/分析 1.txt"
        app = App(self.path)
        try:
            topic = app.db.tree()[0]["id"]
            other = app.db.new("另一个课题")
            params = dict(topic=topic, path=topic_path)
            h = app.call("file.write", dict(params, hash="absent", text="原始读数\nΔE"))
            self.assertIn(topic_path, [r["path"] for r in app.call("files", params)])
            self.assertIsNone(app.call("file.read", dict(params, topic=other))["text"])
            app.call("file.write", dict(params, hash=h, text="改后"))
            with self.assertRaisesRegex(ValueError, "变化"):
                app.call("file.write", dict(params, hash=h, text="不应覆盖"))
        finally:
            app.close()
        app = App(self.path)
        self.addCleanup(app.close)
        info = app.call("file.read", params)
        self.assertEqual(info["text"], "改后")
        old = app.call("file.version", dict(params, id=info["versions"][0]["id"]))
        self.assertEqual(old, "原始读数\nΔE")
        self.assertEqual(app.call("usage"), [])

    def test_no_devices_streams_or_trailing_names(self):
        with patch.object(host, "WINDOWS", True):
            self.assertEqual(work.local_name("试验/标签 α-01.txt"), "试验/标签 α-01.txt")
            for name in [
                "NUL",
                "aux.txt",
                "Lpt1.csv",
                "COM¹",
                "CONIN$",
                "AUX .out",
                "bad.",
                "raw:alt",
                "a\\b",
                "a*?",
                "C:/entry",
                "LPT9/run",
                "a/../b",
                "//server/a",
            ]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    work.local_name(name)

    def test_windows_cli_rejects_shell_wrappers_and_supports_known_npm(self):
        wrapper = self.path / "codex.cmd"
        wrapper.write_text("not executed", encoding="utf-8")
        exe = self.path / "native.exe"
        exe.touch()
        self.assertEqual(providers.windows_cli("codex", str(exe)), str(exe))
        self.assertFalse(providers.windows_cli("codex", str(wrapper)))
        module = self.path / "node_modules/@openai/codex/bin/codex.js"
        module.parent.mkdir(parents=True)
        module.touch()
        with patch("shutil.which", return_value=str(self.path / "node.exe")):
            self.assertEqual(providers.windows_cli("codex", str(wrapper)), str(module))
            self.assertFalse(providers.windows_cli("agy", str(wrapper)))

    def test_windows_never_reuses_mac_key(self):
        key = self.path / "fake.key"
        key.write_text("fixture")
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(providers, "DS_KEY", key),
            patch.object(host, "WINDOWS", True),
            patch("urllib.request.build_opener") as api,
        ):
            self.assertFalse(providers.providers()["deepseek"]["available"])
            with self.assertRaisesRegex(RuntimeError, "DEEPSEEK_API_KEY"):
                providers.deepseek("deepseek-flash", "test", threading.Event(), lambda text: None)
            api.assert_not_called()

    def test_long_argument_never_reaches_shell(self):
        with (
            patch.object(host, "WINDOWS", True),
            patch.object(providers, "executable", return_value="agy.exe"),
            patch("subprocess.Popen") as launch,
        ):
            with self.assertRaisesRegex(ValueError, "命令行"):
                providers.invoke(
                    dict(provider="gemini", model="gemini-test", effort=""),
                    "离子" * 20000,
                    self.path,
                    threading.Event(),
                )
            launch.assert_not_called()

    def test_static_share_only_explicit_roles(self):
        response = Mock(status=200)
        response.headers = Message()
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.read.return_value = (
            '<title>测试</title><script>ignored</script><p data-message-role="user">问题</p>'
            '<p data-message-role="assistant">答复</p>'
        ).encode()
        with patch("http.client.HTTPSConnection") as connect:
            with self.assertRaises(ValueError):
                readers.static_share("https://example.org/share/aaaa")
            connect.assert_not_called()
            conn = connect.return_value
            conn.getresponse.return_value = response
            result = readers.static_share("https://chatgpt.com/share/demo1234?token=ignored")
            self.assertEqual([r["content"] for r in result["messages"]], ["问题", "答复"])
            self.assertEqual(conn.request.call_args.args, ("GET", "/share/demo1234"))
            response.status = 302
            with self.assertRaises(ValueError):
                readers.static_share("https://chatgpt.com/share/demo1234")
            self.assertEqual(conn.request.call_count, 2)
            response.status = 200
            response.read.return_value = b"<body>Welcome, please log in</body>"
            with self.assertRaises(ValueError):
                readers.static_share("https://chatgpt.com/share/demo1234")

    def test_pdf_backend(self):
        try:
            import pypdf  # noqa: F401
        except ImportError:
            if os.name == "nt":
                self.fail("Run pip install -r requirements-windows.txt")
            self.skipTest("The native Mac build uses PDFKit")
        self.assertEqual(
            readers.pdf_pages(pdf_fixture()), ["first-pdf-marker", "second-pdf-marker"]
        )

    def test_windows_terminal_reconnect_and_environment(self):
        class Console:
            pid = 701
            out = queue.Queue()
            write = Mock()
            set_size = Mock()

            def read(self, blocking):
                return self.out.get(timeout=4)

            def iseof(self):
                return True

        fake = Console()
        events = queue.Queue()
        terminal = win_terminal.Terms(lambda tag, payload: events.put((tag, payload)))
        with patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "test",
                "DEEPSEEK_API_KEY": "test",
                "AILAB3_HOME": "test",
                "PYTHONPATH": "test",
            },
        ):
            env = win_terminal.environment()
            for name in ("OPENAI_API_KEY=", "DEEPSEEK_API_KEY=", "AILAB3_HOME=", "PYTHONPATH="):
                self.assertNotIn(name, env)
        with patch.object(win_terminal, "spawn", return_value=fake) as start:
            initial = terminal.open("a", self.path, 80, 25)
            fake.out.put("首行\n")
            self.assertEqual(events.get(timeout=2)[0], "pty")
            restored = terminal.open("a", self.path, 71, 28)
            self.assertEqual(restored["pid"], initial["pid"])
            self.assertEqual(base64.b64decode(restored["data"]).decode(), "首行\n")
            start.assert_called_once()
            terminal.feed("a", data="echo 中文\r")
            fake.write.assert_called_once_with("echo 中文\r")
            with self.assertRaises(ValueError):
                terminal.feed("a", data="文" * 24000)
            fake.out.put("")
            self.assertEqual(events.get(timeout=2)[0], "pty-exit")
            self.assertNotIn("a", terminal.sessions)
