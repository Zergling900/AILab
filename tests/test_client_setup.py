"""The first start, packages and sign-in are all tested without real clients or network."""

import hashlib
import io
import os
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.request
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import client_packages as packages
from ailab3 import client_setup, host, providers
from ailab3.app import App
from ailab3.store import Store


class FirstRun(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="我的研究室 ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.find = self.enterContext(patch.object(providers, "executable", return_value=""))

    def test_fresh_and_skip_do_not_probe_until_explicit_refresh(self):
        app = App(self.home)
        try:
            state = app.call("bootstrap")
            self.find.assert_not_called()
            self.assertEqual(state["clientMode"], "ask")
            self.assertFalse(any(row["available"] for row in state["providers"].values()))
            app.call("setup.skip")
            app.call("send", {"topic": state["topics"][0]["id"], "body": "本机记录", "note": True})
        finally:
            app.close()
        app = App(self.home)
        try:
            self.assertEqual(app.call("bootstrap")["clientMode"], "offline")
            self.find.assert_not_called()
            self.find.side_effect = lambda key: "/example/codex" if key == "gpt" else ""
            self.assertTrue(app.call("refresh")["gpt"]["available"])
            self.assertEqual(app.call("bootstrap")["clientMode"], "on")
            self.assertEqual(app.call("usage"), [])
        finally:
            app.close()
        app = App(self.home)
        self.addCleanup(app.close)
        self.assertEqual(app.call("bootstrap")["clientMode"], "on")
        self.assertTrue(app.call("bootstrap")["providers"]["gpt"]["available"])

    def test_upgrade_with_saved_work_keeps_members_and_skips_welcome(self):
        db = Store(self.home)
        try:
            topic = db.tree()[0]["id"]
            db.post(topic, "旧成员", "answer", "已有研究结论")
            original = db.members(topic)
        finally:
            db.close()
        app = App(self.home)
        self.addCleanup(app.close)
        self.assertEqual(app.call("bootstrap")["clientMode"], "on")
        self.assertEqual(app.db.members(topic), original)
        self.assertFalse(any(m["enabled"] for m in original if m["provider"] == "deepseek"))
        self.assertEqual(app.call("messages", {"topic": topic})["messages"][0]["body"], "已有研究结论")

    def test_selection_is_explicit_and_only_from_curated_clients(self):
        app = App(self.home)
        self.addCleanup(app.close)
        self.enterContext(patch.object(packages, "target", return_value="windows-x64"))
        network = self.enterContext(patch.object(packages, "_open"))
        spawn = self.enterContext(patch("subprocess.Popen"))
        with self.assertRaises(ValueError):
            app.call("setup.install", {"providers": ["gpt"]})
        with self.assertRaisesRegex(ValueError, "检测客户端"):
            app.call("send", {"topic": app.db.tree()[0]["id"], "body": "还没同意"})
        self.assertFalse(app.call("usage"))
        app.call("setup.skip")
        with self.assertRaises(ValueError):
            app.call("setup.login", {"provider": "gpt"})
        with self.assertRaises(ValueError):
            app.call("send", {"topic": app.db.tree()[0]["id"], "body": "不能外发"})
        self.find.return_value = ""
        app.call("refresh")
        for bad in (
            [],
            None,
            "claude",
            [["gpt"]],
            ["../cmd"],
            ["gpt", "gpt"],
            ["gpt", "deepseek"],
            ["https://example.org/tool"],
            ["gpt", "gemini", "claude", "gpt"],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                app.call("setup.install", {"providers": bad})
        with self.assertRaises(ValueError):
            app.call("setup.login", {"provider": "gpt"})
        self.find.return_value = "local-cli"
        with self.assertRaisesRegex(ValueError, "不会重复"):
            app.call("setup.install", {"providers": ["gpt"]})
        with self.assertRaises(ValueError):
            app.call("settings", {"key": "clientMode", "value": "on"})
        self.assertEqual(app.call("usage"), [])
        network.assert_not_called()
        spawn.assert_not_called()

    def test_already_opened_blank_legacy_window_still_asks(self):
        Store(self.home).close()
        app = App(self.home)
        self.addCleanup(app.close)
        self.assertEqual(app.call("setup.status")["mode"], "ask")
        self.find.assert_not_called()

    @staticmethod
    def finish(app):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = app.call("setup.status")
            if not state["busy"]:
                return state
            time.sleep(0.01)
        raise AssertionError("setup did not finish")

    def test_independent_partial_failure_and_explicit_retry(self):
        events = []
        self.enterContext(patch.object(packages, "target", return_value="mac-arm64"))
        app = App(self.home, lambda name, data: events.append((name, data)))
        self.addCleanup(app.close)
        attempted, installed = [], set()
        self.find.side_effect = lambda key: "fixture" if key in installed else ""
        app.call("refresh")

        def install(key, stop, progress):
            attempted.append(key)
            progress("download", 5)
            if len(attempted) == 1:
                raise URLError("never print the private signed URL")
            installed.add(key)

        with patch.object(packages, "install", side_effect=install):
            app.call("setup.install", {"providers": ["gpt", "gemini"]})
            result = self.finish(app)
            self.assertEqual(attempted, ["gpt", "gemini"])
            self.assertEqual(result["jobs"]["gpt"]["stage"], "error")
            self.assertNotIn("private signed", str(result))
            self.assertTrue(result["found"]["gemini"])
            self.assertFalse(result["found"]["gpt"])
            self.assertTrue(app.call("bootstrap")["providers"]["gemini"]["available"])
            app.call("setup.install", {"providers": ["gpt"]})
            self.assertTrue(self.finish(app)["found"]["gpt"])
            self.assertEqual(attempted, ["gpt", "gemini", "gpt"])
        self.assertEqual(
            [d["busy"] for k, d in events if k == "setup-activity"], [True, False, True, False]
        )
        self.assertFalse(app.call("usage"))

    def test_progress_is_visible_double_start_blocked_and_cancel_skips_queue(self):
        self.enterContext(patch.object(packages, "target", return_value="windows-x64"))
        app = App(self.home)
        self.addCleanup(app.close)
        app.call("refresh")
        started = threading.Event()

        def block(key, stop, progress):
            progress("download", 256)
            started.set()
            stop.wait(2)
            raise InterruptedError

        with patch.object(packages, "install", side_effect=block) as install:
            app.call("setup.install", {"providers": ["gpt", "claude"]})
            self.assertTrue(started.wait(2))
            self.assertEqual(app.call("setup.status")["jobs"]["gpt"]["received"], 256)
            with self.assertRaisesRegex(ValueError, "等待"):
                app.call("setup.install", {"providers": ["gemini"]})
            with self.assertRaises(ValueError):
                app.call("refresh")
            app.call("setup.cancel")
            result = self.finish(app)
            self.assertEqual(install.call_count, 1)
            self.assertEqual([v["stage"] for v in result["jobs"].values()], ["cancelled", "cancelled"])

    def test_cancelling_the_next_download_keeps_the_first_client_available(self):
        self.enterContext(patch.object(packages, "target", return_value="mac-arm64"))
        app = App(self.home)
        self.addCleanup(app.close)
        app.call("refresh")
        second = threading.Event()
        installed = set()
        self.find.side_effect = lambda key: "synthetic" if key in installed else ""

        def stage(key, stop, progress):
            if key == "gpt":
                installed.add(key)
                return
            second.set()
            stop.wait(3)
            raise InterruptedError

        with patch.object(packages, "install", side_effect=stage):
            app.call("setup.install", {"providers": ["gpt", "gemini"]})
            self.assertTrue(second.wait(2))
            state = app.call("setup.status")
            self.assertTrue(state["busy"] and state["found"]["gpt"])
            app.call("setup.cancel")
            result = self.finish(app)
        self.assertEqual(result["jobs"]["gpt"]["stage"], "ready")
        self.assertEqual(result["jobs"]["gemini"]["stage"], "cancelled")
        self.assertTrue(app.call("bootstrap")["providers"]["gpt"]["available"])

    def test_auth_requires_action_no_shell_output_or_project(self):
        self.find.return_value = str(self.home / "a & b cli")
        app = App(self.home)
        self.addCleanup(app.close)
        with (
            patch.dict(
                os.environ,
                {
                    "DEEPSEEK_API_KEY": "private",
                    "ANTHROPIC_API_KEY": "private",
                    "OPENAI_API_KEY": "private",
                    "AILAB3_HOME": str(self.home),
                },
            ),
            patch.object(client_setup.subprocess, "Popen") as spawn,
        ):
            proc = spawn.return_value.__enter__.return_value
            proc.poll.return_value = 1
            proc.returncode = 1
            app.call("refresh")
            spawn.assert_not_called()
            for provider, check, login in (
                ("claude", ["auth", "status"], ["auth", "login"]),
                ("gpt", ["login", "status"], ["login"]),
                ("gemini", ["login", "--status"], ["login"]),
            ):
                proc.returncode = 1
                app.call("setup.check", {"provider": provider})
                self.assertEqual(self.finish(app)["jobs"][provider]["stage"], "signIn")
                self.assertEqual(spawn.call_args.args[0], [self.find.return_value, *check])
                proc.returncode = 0
                app.call("setup.login", {"provider": provider, "args": ["danger"]})
                result = self.finish(app)
                self.assertEqual(result["jobs"][provider]["stage"], "signedIn")
                self.assertEqual(spawn.call_args_list[-2].args[0], [self.find.return_value, *login])
                self.assertEqual(spawn.call_args.args[0], [self.find.return_value, *check])
                opts = spawn.call_args.kwargs
                self.assertFalse(opts.get("shell"))
                self.assertEqual(opts["stdout"], client_setup.subprocess.DEVNULL)
                self.assertEqual(opts["stderr"], client_setup.subprocess.DEVNULL)
                self.assertNotIn("private", opts["env"].values())
                self.assertNotIn("AILAB3_HOME", opts["env"])
                self.assertNotIn(str(self.home), opts["cwd"])
                self.assertNotIn("private", str(result))
        self.assertEqual(app.call("usage"), [])
        self.assertFalse(app.db.one("SELECT 1 FROM messages"))


class Response(io.BytesIO):
    def __init__(self, payload):
        super().__init__(payload)
        self.headers = {}
        self.status = 200


def bundle(entries):
    out = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as archive:
        for name, data in entries:
            entry = tarfile.TarInfo(name)
            if data is None:
                entry.type = tarfile.SYMTYPE
                entry.linkname = "../elsewhere"
                archive.addfile(entry)
            else:
                entry.size = len(data)
                entry.mode = 0o755
                archive.addfile(entry, io.BytesIO(data))
    return out.getvalue()


class ClientPaths(unittest.TestCase):
    def test_missing_user_directory_does_not_break_discovery_or_install_in_cwd(self):
        for settings in ({}, {"LOCALAPPDATA": "relative"}):
            with (
                self.subTest(settings=settings),
                patch.dict(os.environ, settings, clear=True),
                patch.object(host, "WINDOWS", True),
                patch.object(packages, "target", return_value="windows-x64"),
                patch.object(Path, "home", side_effect=RuntimeError("no user profile")),
                patch.object(packages, "_open") as request,
            ):
                self.assertIsNone(packages.directory())
                self.assertEqual(packages.installed("gpt"), "")
                with self.assertRaisesRegex(packages.InstallError, "安装目录不可用"):
                    packages.install("gpt", threading.Event(), lambda *_: None)
                request.assert_not_called()


class Downloads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="测试 安装 & ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "clients"
        self.enterContext(patch.object(packages, "directory", return_value=self.root))
        self.cancel = threading.Event()

    def run_install(self, platform, key, body, actual=None, progress=None):
        spec = packages.PACKAGES[platform][key]
        digest = (hashlib.sha512 if key == "gemini" else hashlib.sha256)(body).hexdigest()
        pkg = replace(spec, size=len(body), digest=digest)
        with (
            patch.dict(packages.PACKAGES[platform], {key: pkg}),
            patch.object(packages, "target", return_value=platform),
            patch.object(
                packages, "_open", return_value=Response(actual if actual is not None else body)
            ) as request,
        ):
            packages.install(key, self.cancel, progress or (lambda *args: None))
            request.assert_called_once_with(spec.url)
            path = packages.installed(key)
            self.assertEqual(path, str(self.root / key / spec.entry))
            return Path(path)

    def test_actual_catalog_is_https_fixed_size_and_pin(self):
        for os_name in ("windows-x64", "mac-arm64"):
            catalog = packages.PACKAGES[os_name]
            self.assertEqual(set(catalog), {"gpt", "claude", "gemini"})
            for key, pkg in catalog.items():
                self.assertTrue(
                    pkg.url.startswith(
                        {
                            "gpt": "https://github.com/openai/codex/releases/download/",
                            "gemini": "https://storage.googleapis.com/antigravity-public/antigravity-cli/",
                            "claude": "https://downloads.claude.ai/claude-code-releases/",
                        }[key]
                    )
                )
                self.assertIn(pkg.version, pkg.url)
                self.assertRegex(pkg.digest, "^[0-9a-f]{128}$" if key == "gemini" else "^[0-9a-f]{64}$")
                self.assertTrue(10000000 < pkg.size < 600000000)
                self.assertEqual(pkg.entry.endswith(".exe"), os_name == "windows-x64")

    def test_only_codex_can_redirect_to_the_exact_official_asset_host(self):
        mac = packages.PACKAGES["mac-arm64"]
        with patch.object(urllib.request, "build_opener") as build:
            packages._open(mac["gpt"].url)
            redirect = build.call_args.args[1]
        request = urllib.request.Request(mac["gpt"].url)
        exact = "https://release-assets.githubusercontent.com/example"
        self.assertEqual(redirect.redirect_request(request, None, 302, "", {}, exact).full_url, exact)
        for src, dest in (
            (request, "http://release-assets.githubusercontent.com/example"),
            (request, "https://release-assets.githubusercontent.com.example.org/payload"),
            (request, "https://release-assets.githubusercontent.com@localhost/payload"),
            (request, "file:///path/elsewhere"),
            (urllib.request.Request(mac["gemini"].url), exact),
            (urllib.request.Request(exact), exact),
        ):
            with self.subTest(dest=dest), self.assertRaises(packages.InstallError):
                redirect.redirect_request(src, None, 302, "", {}, dest)

    def test_inconsistent_content_length_and_unexpected_status_are_rejected(self):
        spec = packages.PACKAGES["windows-x64"]["claude"]
        for code, length in ((200, "123"), (206, str(spec.size))):
            stream = Response(b"")
            stream.status = code
            stream.headers = {"Content-Length": length}
            with (
                patch.object(packages, "target", return_value="windows-x64"),
                patch.object(packages, "_open", return_value=stream),
                self.assertRaisesRegex(packages.InstallError, "大小"),
            ):
                packages.install("claude", self.cancel, lambda *_: None)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_insufficient_disk_space_never_opens_network(self):
        with (
            patch.object(packages, "target", return_value="mac-arm64"),
            patch.object(packages.shutil, "disk_usage") as disk,
            patch.object(packages, "_open") as opened,
        ):
            disk.return_value.free = 4096
            with self.assertRaisesRegex(packages.InstallError, "空间不足"):
                packages.install("gpt", self.cancel, lambda *_: None)
            opened.assert_not_called()
            self.assertFalse(list(self.root.iterdir()))

    def test_windows_layout_and_native_files(self):
        path = self.run_install(
            "windows-x64",
            "gpt",
            bundle(
                [
                    ("bin/codex.exe", b"cli"),
                    ("codex-resources/codex-command-runner.exe", b"helper"),
                    ("codex-path/rg.exe", b"rg"),
                    ("codex-package.json", b"{}"),
                ]
            ),
        )
        self.assertEqual(path.read_bytes(), b"cli")
        self.assertEqual(
            (self.root / "gpt/codex-resources/codex-command-runner.exe").read_bytes(), b"helper"
        )
        for key in ["claude", "gemini"]:
            self.assertEqual(self.run_install("windows-x64", key, b"pe").read_bytes(), b"pe")

    def test_macos_agy_is_renamed_and_detected_without_global_path(self):
        path = self.run_install("mac-arm64", "gemini", bundle([("antigravity", b"native")]))
        self.assertEqual(path.name, "agy")
        self.assertTrue(os.access(path, os.X_OK))
        self.assertEqual(path.read_bytes(), b"native")
        original = Path.is_file
        with (
            patch.object(packages, "target", return_value="mac-arm64"),
            patch.object(host, "WINDOWS", False),
            patch.object(providers, "HOME", self.root),
            patch.object(providers.shutil, "which", return_value=None),
            patch.dict(os.environ, {}, clear=True),
            patch.object(Path, "is_file", lambda p: p == path and original(p)),
        ):
            self.assertEqual(providers.executable("gemini"), str(path))

    def test_invalid_data_cancellation_and_existing_directory_never_publish(self):
        for actual in (b"fake", b"a", b"oversized"):
            with self.subTest(actual=actual), self.assertRaises(packages.InstallError):
                self.run_install("windows-x64", "claude", b"real", actual)
            self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(InterruptedError):
            self.run_install("windows-x64", "claude", b"real", progress=lambda *_: self.cancel.set())
        self.assertEqual(list(self.root.iterdir()), [])
        self.cancel.clear()
        old = self.root / "claude"
        old.mkdir()
        (old / "personal").write_text("saved")
        with self.assertRaisesRegex(packages.InstallError, "未覆盖"):
            self.run_install("windows-x64", "claude", b"real")
        self.assertEqual((old / "personal").read_text(), "saved")

    def test_no_archive_traversal_links_special_files_or_missing_entry(self):
        for name, data in [
            ("bin/../../evil", b"bad"),
            ("bin/CON.exe", b"bad"),
            ("bin/codex", None),
            ("bin/codex:ads", b"bad"),
            ("bin/other", b"bad"),
            ("/bin/codex", b"bad"),
        ]:
            with self.subTest(name=name), self.assertRaises(packages.InstallError):
                self.run_install("mac-arm64", "gpt", bundle([(name, data)]))
            self.assertFalse((self.root / "gpt").exists())
            self.assertFalse((self.root / "evil").exists())

    def test_unsupported_platform_never_downloads(self):
        with (
            patch.object(packages, "target", return_value=""),
            patch.object(packages, "_open") as request,
        ):
            with self.assertRaisesRegex(packages.InstallError, "平台"):
                packages.install("gpt", self.cancel, lambda *_: None)
            request.assert_not_called()

    def test_windows_official_agy_location_precedes_managed_copy(self):
        location = self.root / "agy/bin/agy.exe"
        location.parent.mkdir(parents=True)
        location.touch()
        with (
            patch.dict(os.environ, {"LOCALAPPDATA": str(self.root)}, clear=True),
            patch.object(host, "WINDOWS", True),
            patch.object(providers.shutil, "which", return_value=None),
            patch.object(providers, "HOME", self.root),
            patch.object(packages, "installed") as fallback,
        ):
            self.assertEqual(providers.executable("gemini"), str(location))
            fallback.assert_not_called()
