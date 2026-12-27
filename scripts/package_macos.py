"""Prepare a signed app's resources, or build and test its read-only Apple Silicon DMG."""

from __future__ import annotations

import argparse
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from guide import copy_examples, render
from notices import generate
from package_windows import ROOT, VERSION, digest

PRODUCT = ROOT / "src-tauri/target/release/bundle/macos/AILab3.app"
STEM = f"AILab3-{VERSION}-macos-arm64"
NOTICES = "Third-party notices.txt"
GUIDE = "开始使用.html"


def run(*args):
    subprocess.run(args, check=True, timeout=180)


def add_resources(app):
    folder = app / "Contents/Resources"
    generate(folder / NOTICES, "aarch64-apple-darwin")
    (folder / GUIDE).write_text(render("macos"), encoding="utf-8")


def check_contents(app):
    """Allow the relative framework links, never a reference outside the bundle."""
    root = app.resolve(strict=True)
    for p in root.rglob("*"):
        if p.is_symlink() and (
            os.path.isabs(os.readlink(p)) or not p.resolve(strict=True).is_relative_to(root)
        ):
            raise ValueError("Unexpected link in bundle: " + str(p.relative_to(root)))
        name = p.name.lower()
        if name in {
            ".git",
            ".local",
            "projects",
            ".env",
            "auth.json",
            "credentials.json",
            "aiscope.app",
            "aiscope_fastcore",
            "aiscope_fastcore.exe",
            "aiscope.exe",
        } or name.endswith((".sqlite", ".sqlite3", ".key", ".pfx", ".jsonl", ".md3", ".cube")):
            raise ValueError("Unexpected file in bundle: " + str(p.relative_to(root)))
    info = plistlib.loads((root / "Contents/Info.plist").read_bytes())
    if (
        info["CFBundleIdentifier"] != "io.github.zergling900.ailab3"
        or info["CFBundleShortVersionString"] != VERSION
        or info["CFBundleVersion"] != VERSION
        or info["CFBundleExecutable"] != "ailab3"
    ):
        raise ValueError("Unexpected bundle identity or version")
    resources = root / "Contents/Resources"
    if not (resources / GUIDE).is_file() or "Atsushi M. Ito" not in (resources / NOTICES).read_text(
        "utf-8"
    ):
        raise ValueError("Missing guide or notices")
    for binary in (
        root / "Contents/MacOS/ailab3",
        *(resources / "engine" / name for name in ("ailab3-engine", "ailab3-pdf", "ailab3-share")),
    ):
        if not os.access(binary, os.X_OK):
            raise ValueError("Missing executable: " + binary.name)
        # Xcode 16 interprets every argument after -verify_arch as an architecture.
        run("lipo", binary, "-verify_arch", "arm64")
    run("codesign", "--verify", "--deep", "--strict", root)


def check_image(image, destination):
    """Mount read-only and check the copied app, just as a user installs it."""
    run("hdiutil", "verify", "-quiet", image)
    mount = destination / "mount"
    mount.mkdir()
    run("hdiutil", "attach", "-quiet", "-readonly", "-nobrowse", "-mountpoint", mount, image)
    try:
        if os.readlink(mount / "Applications") != "/Applications":
            raise ValueError("Missing Applications link")
        app = destination / "安装 检查/AILab3.app"
        app.parent.mkdir()
        run("ditto", mount / "AILab3.app", app)
        for name in (GUIDE, NOTICES):
            if digest(mount / name) != digest(app / "Contents/Resources" / name):
                raise ValueError("Inconsistent guide or notices")
    finally:
        for attempt in range(3):
            if (
                subprocess.run(
                    ["hdiutil", "detach", "-quiet", mount], check=False, timeout=60
                ).returncode
                == 0
            ):
                break
            if attempt == 2:
                raise RuntimeError("Unable to unmount test disk")
            time.sleep(2)
    check_contents(app)
    engine = app / "Contents/Resources/engine/ailab3-engine"
    for script in ("check_broker.py", "check_imports.py", "check_appearance.py"):
        run(sys.executable, "-B", ROOT / "scripts" / script, "--engine", engine)
    print("PASS: macOS DMG, drag-copy, arm64, signature, offline guide and installed engine")


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    image = out / (STEM + ".dmg")
    hashes = out / (STEM + ".sha256")
    if image.exists() or hashes.exists():
        raise FileExistsError("Choose a new --out directory to keep the earlier build")
    check_contents(PRODUCT)
    with tempfile.TemporaryDirectory(prefix="ailab3-dmg-", dir=out) as temp:
        root = Path(temp).resolve()
        stage = root / "disk"
        stage.mkdir()
        run("ditto", PRODUCT, stage / PRODUCT.name)
        (stage / "Applications").symlink_to("/Applications")
        for name in (GUIDE, NOTICES):
            shutil.copyfile(PRODUCT / "Contents/Resources" / name, stage / name)
        copy_examples(stage)
        built = root / image.name
        run(
            "hdiutil",
            "create",
            "-quiet",
            "-volname",
            "AILab3",
            "-srcfolder",
            stage,
            "-fs",
            "HFS+",
            "-format",
            "UDZO",
            built,
        )
        check_image(built, root)
        built.replace(image)
    checksum = digest(image)
    hashes.write_text(f"{checksum}  {image.name}\n", encoding="ascii")
    print(image, checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--resources", type=Path, help="add documentation before signing")
    group.add_argument("--out", type=Path, help="build a disk image of the signed bundle")
    args = parser.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        parser.error("Use an Apple Silicon Mac")
    if args.resources:
        add_resources(args.resources)
    else:
        build(args.out)
