"""Offline checks for release inputs and accidental data exposure."""

import hashlib
import json
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "engine")]
import guide
import installer_windows
import notices
import package_macos
import package_windows as pack
from ailab3 import __version__
from verify_package import verify


class Distribution(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="发布 试验-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_notices_preserve_project_and_dependency_terms(self):
        (self.root / "LICENSE").write_text("Example third-party terms", encoding="utf-8")
        npm = [(self.root, "react", "1.0.0", "MIT", "npm")]
        crates = [(self.root, "example", "1.2.3", "MPL-2.0", "crates.io")]
        output = self.root / "result.txt"
        with patch.object(notices, "npm_dependencies", return_value=npm), patch.object(
            notices, "rust_dependencies", return_value=crates
        ):
            notices.generate(output, "x86_64-pc-windows-msvc")
        text = output.read_text(encoding="utf-8")
        self.assertIn((ROOT / "LICENSE").read_text(encoding="utf-8").strip(), text)
        self.assertIn("Copyright (c) 2026 Zergling900", text)
        self.assertIn("Example third-party terms", text)
        self.assertIn("https://crates.io/crates/example/1.2.3", text)
        self.assertIn((ROOT / "docs/licenses/AIScope.txt").read_text(encoding="utf-8").strip(), text)

    def test_version_matches_locked_project(self):
        self.assertEqual(pack.VERSION, __version__)
        cargo = tomllib.loads((ROOT / "src-tauri/Cargo.toml").read_text("utf-8"))
        lock = tomllib.loads((ROOT / "src-tauri/Cargo.lock").read_text("utf-8"))
        versions = [p["version"] for p in lock["package"] if p["name"] == "ailab"]
        self.assertEqual(versions, [__version__])
        self.assertEqual(cargo["package"]["version"], __version__)
        config = json.loads((ROOT / "src-tauri/tauri.conf.json").read_text("utf-8"))
        self.assertEqual(config["version"], __version__)
        self.assertIn("icons/icon.ico", config["bundle"]["icon"])
        self.assertTrue((ROOT / "src-tauri/icons/icon.ico").read_bytes().startswith(b"\0\0\1\0"))

    def test_name_and_upgrade_identity_across_packaging(self):
        config = json.loads((ROOT / "src-tauri/tauri.conf.json").read_text("utf-8"))
        package = json.loads((ROOT / "package.json").read_text("utf-8"))
        self.assertEqual(package["name"], "ailab")
        self.assertEqual(config["productName"], "AILab")
        self.assertEqual(config["app"]["windows"][0]["title"], "AILab")
        self.assertEqual(config["identifier"], "io.github.zergling900.ailab3")
        self.assertEqual(package_macos.PRODUCT.name, "AILab.app")
        self.assertEqual(pack.STEM, f"AILab-{__version__}-windows-x64")
        self.assertEqual(package_macos.STEM, f"AILab-{__version__}-macos-arm64")
        installer = (ROOT / "scripts/installer.iss").read_text("utf-8").splitlines()
        self.assertIn("AppId=" + config["identifier"], installer)
        self.assertIn("AppName=AILab", installer)
        self.assertIn("UsePreviousAppDir=yes", installer)
        self.assertIn(r"UninstallDisplayIcon={app}\AILab.exe", installer)
        self.assertIn("<title>AILab</title>", (ROOT / "index.html").read_text("utf-8"))
        ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
        release = (ROOT / ".github/workflows/release.yml").read_text("utf-8")
        self.assertIn("pattern: AILab-*", release)
        for target in ("macos-arm64", "windows-x64"):
            self.assertIn(f"name: AILab-{target}", ci)
        self.assertNotIn("AILab3-", ci + release)

    def test_pinned_downloads_and_offline_cache(self):
        deps = list(pack.dependencies())
        self.assertEqual(len(deps), 3)
        for url, sha in deps:
            self.assertRegex(url, r"^https://(www\.python\.org|files\.pythonhosted\.org)/")
            self.assertRegex(sha, r"^[0-9a-f]{64}$")
        url = deps[0][0]
        with patch("urllib.request.urlopen") as network:
            with self.assertRaises(FileNotFoundError):
                pack.fetch(self.root, url, deps[0][1], True)
            cached = self.root / url.split("/")[-1]
            cached.write_bytes(b"sample")
            with self.assertRaises(ValueError):
                pack.fetch(self.root, url, deps[0][1], True)
            sha = hashlib.sha256(b"sample").hexdigest()
            self.assertEqual(pack.fetch(self.root, url, sha, True), cached)
            network.assert_not_called()

    def test_unsafe_archive_paths_are_rejected(self):
        for i, name in enumerate(
            ["../outside", "a/../../outside", r"dir\child", "/outside", "a:b", "a\x00b"]
        ):
            with self.subTest(name=name):
                source = self.root / f"{i}.zip"
                with ZipFile(source, "w") as z:
                    # ZipInfo sanitizes backslashes on Windows. Preserve the original test
                    # bytes in both headers so all hosts actually test the same input.
                    info = ZipInfo()
                    info.filename = info.orig_filename = name
                    z.writestr(info, b"example")
                with ZipFile(source) as z:
                    self.assertEqual(z.infolist()[0].orig_filename, name)
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    pack.unpack(source, self.root / "engine")
        self.assertFalse((self.root / "outside").exists())

    def test_extra_file_is_not_in_the_inventory(self):
        source = self.root / "bad.zip"
        with ZipFile(source, "w") as z:
            z.writestr(
                "AILab/manifest.json",
                json.dumps({"version": pack.VERSION, "platform": "windows-x64", "files": {}}),
            )
            z.writestr("AILab/projects/person.txt", "fixture only")
        with self.assertRaisesRegex(ValueError, "inventory"):
            verify(source)

    def test_detect_wrong_executable_and_avoid_duplicate_outputs(self):
        for data in [b"not an exe", b"MZ" + b"\0" * 62]:
            with self.assertRaises(ValueError):
                pack.check_pe(data)
        archive = self.root / (pack.STEM + ".zip")
        archive.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            pack.package(type("Args", (), {"out": self.root}))
        self.assertEqual(archive.read_bytes(), b"original")

    def test_package_is_a_positive_list(self):
        self.assertNotIn("terminal", pack.MODULES)
        self.assertIn("win_terminal", pack.MODULES)
        self.assertIn("host", pack.MODULES)
        self.assertIn("client_setup", pack.MODULES)
        self.assertIn("client_packages", pack.MODULES)
        self.assertEqual(len(set(pack.MODULES)), len(pack.MODULES))
        with patch.object(pack, "ROOT", self.root), patch.object(pack, "MODULES", ["app"]):
            src = self.root / "engine"
            (src / "ailab3").mkdir(parents=True)
            (src / "ailab3/app.py").write_text("v = 1")
            (src / "entry.py").write_text("pass")
            (src / "ailab3/person.py").write_text("private = 1")
            (src / "ailab3/desk.sqlite3").write_bytes(b"demo")
            dest = self.root / "pack"
            dest.mkdir()
            pack.copy_code(dest)
            self.assertEqual(
                sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()),
                ["ailab3/app.pyc", "entry.pyc"],
            )

    def test_offline_guide_has_local_navigation(self):
        html = guide.render()
        links = re.findall(r'href="#(part\d+)"', html)
        self.assertGreater(len(links), 12)
        self.assertEqual(len(links), len(set(links)))
        self.assertEqual(set(links), set(re.findall(r'id="(part\d+)"', html)))
        for label in ["AILab.exe", "Ctrl+N", "仅记笔记", "desk.sqlite3", "WebView2"]:
            self.assertIn(label, html)
        self.assertNotRegex(html, "<script|<iframe|<img|<link |<form|javascript:")
        self.assertNotIn("<script", guide.inline("<script>untrusted</script>"))
        self.assertIn('href="https://developer.microsoft.com/', html)

    def test_platform_guides_and_example_allowlist(self):
        mac = guide.render("macos")
        for manual in (mac, guide.render()):
            for label in ("检测本机", "下载并安装", "检查登录", "连接 AI", "先记笔记"):
                self.assertIn(label, manual)
        self.assertIn("macos-arm64", mac)
        self.assertIn("⌘F", mac)
        self.assertNotIn("windows-x64-setup.exe", mac)
        self.assertIn("windows-x64-setup.exe", guide.render())
        guide.copy_examples(self.root)
        self.assertEqual(
            {p.name for p in (self.root / "示例").iterdir()},
            {
                "verification.json",
                "studio.evidence.json",
                "adatom-evidence.json",
                "reed.adatom-theme.json",
                "adatom-demo.csv",
                "adatom-demo.md",
            },
        )

    def test_mac_bundle_rejects_private_material_and_escaping_links(self):
        app = self.root / "Test.app"
        app.mkdir()
        secret = app / "desk.sqlite3"
        secret.write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "Unexpected file"):
            package_macos.check_contents(app)
        if sys.platform == "darwin":
            other = self.root / "Link.app"
            other.mkdir()
            (other / "external").symlink_to(secret)
            with self.assertRaisesRegex(ValueError, "link"):
                package_macos.check_contents(other)

    def test_windows_setup_requires_verified_source_and_isolated_ci(self):
        archive = self.root / (pack.STEM + ".zip")
        archive.write_bytes(b"changed")
        archive.with_suffix(".sha256").write_text("0" * 64 + "  " + archive.name)
        with self.assertRaisesRegex(ValueError, "digest"):
            installer_windows.build(archive)
        with (
            patch.dict("os.environ", {"RUNNER_ENVIRONMENT": "self-hosted"}),
            self.assertRaisesRegex(ValueError, "GitHub-hosted"),
        ):
            installer_windows.test_installer(archive)
        self.assertFalse((self.root / (installer_windows.NAME + ".exe")).exists())
