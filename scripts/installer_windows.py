"""Compile a per-user Inno Setup installer from the tested portable package."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from package_windows import ROOT, STEM, VERSION, digest
from verify_package import require, verify

NAME = STEM + "-setup"


def compiler():
    paths = [
        Path(os.environ[key]) / "Inno Setup 6" / "ISCC.exe"
        for key in ("ProgramFiles(x86)", "ProgramFiles")
        if key in os.environ
    ]
    found = shutil.which("ISCC.exe")
    if found:
        paths.append(Path(found))
    for path in paths:
        if path.is_file():
            return path
    raise RuntimeError("Install Inno Setup 6.3+ first. See docs/DEVELOPMENT.md")


def validate_archive(archive):
    require(archive.name == STEM + ".zip", "Unexpected release name")
    expected = archive.with_suffix(".sha256").read_text("ascii").split()
    require(expected == [digest(archive), archive.name], "ZIP digest mismatch")
    verify(archive)


def build(archive):
    validate_archive(archive)
    target = archive.with_name(NAME + ".exe")
    checksum = target.with_suffix(".sha256")
    if target.exists() or checksum.exists():
        raise FileExistsError("Choose a new output directory, preserving the earlier release")
    with tempfile.TemporaryDirectory(prefix="inno-", dir=archive.parent) as tmp:
        stage = Path(tmp)
        with ZipFile(archive) as zipped:
            zipped.extractall(stage)
        shutil.copyfile(ROOT / "src-tauri/icons/icon.ico", stage / "icon.ico")
        template = (ROOT / "scripts/installer.iss").read_text("utf-8")
        (stage / "setup.iss").write_text(template, encoding="utf-8-sig")
        subprocess.run(
            [
                compiler(),
                "/Qp",
                f"/DReleaseVersion={VERSION}",
                f"/DReleaseName={NAME}",
                "setup.iss",
            ],
            check=True,
            cwd=stage,
            timeout=240,
        )
        (stage / target.name).replace(target)
    value = digest(target)
    checksum.write_text(f"{value}  {target.name}\n", encoding="ascii")
    print(target, value)


def test_upgrade(setup, base, flags):
    """Install a minimal 0.7-shaped fixture, then use the real current installer.

    The hosted-runner guard in test_installer must run first. No network access
    or previous release binaries are needed.
    """
    stage = base / "fixture"
    folder = base / "旧版 工作台"
    stage.mkdir()
    programs = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
    previous = programs / "AILab3"
    current = programs / "AILab"
    require(not previous.exists() and not current.exists(), "Unexpected Start menu state")
    binary = stage / "AILab3.exe"
    binary.write_bytes(b"synthetic previous program, never executed")
    (stage / "manifest.json").write_text(
        json.dumps({"files": {"AILab3.exe": digest(binary)}}), encoding="utf-8"
    )
    (stage / "fixture.iss").write_text(
        r"""[Setup]
AppId=io.github.zergling900.ailab3
AppVersion=0.7.1
AppName=AILab3
DefaultDirName={localappdata}\Programs\AILab3
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=.
OutputBaseFilename=old-setup
[Files]
Source: "AILab3.exe"; DestDir: "{app}"
Source: "manifest.json"; DestDir: "{app}"
[Icons]
Name: "{userprograms}\AILab3\AILab3"; Filename: "{app}\AILab3.exe"
Name: "{userprograms}\AILab3\AILab3 Guide"; Filename: "{app}\manifest.json"
""",
        encoding="utf-8-sig",
    )
    subprocess.run([compiler(), "/Qp", "fixture.iss"], check=True, cwd=stage, timeout=120)
    subprocess.run([stage / "old-setup.exe", *flags, f"/DIR={folder}"], check=True, timeout=120)
    marker = folder / "keep.txt"
    marker.write_bytes(b"user-owned test note")
    try:
        require((previous / "AILab3.lnk").is_file(), "Old shortcut missing")
        # No /DIR: the stable AppId must carry over the previous installation location.
        subprocess.run([setup, *flags], check=True, timeout=120)
        require((folder / "AILab.exe").is_file(), "Lost original installation location")
        require(not (folder / "AILab3.exe").exists(), "Stale application binary")
        require((current / "AILab.lnk").is_file(), "New shortcut missing")
        require((current / "AILab Guide.lnk").is_file(), "New guide missing")
        require(not (previous / "AILab3.lnk").exists(), "Stale application shortcut")
        require(not (previous / "AILab3 Guide.lnk").exists(), "Stale help shortcut")
        require(len(list(folder.glob("unins*.exe"))) == 1, "Duplicate uninstallers")
    finally:
        subprocess.run([next(folder.glob("unins*.exe")), *flags], check=True, timeout=120)
    require(marker.read_bytes() == b"user-owned test note", "Unrelated file was touched")
    require(not (folder / "AILab.exe").exists(), "Uninstall after upgrade failed")
    print("PASS: previous identity, upgrade in place, menu, uninstall and unrelated file")


def test_installer(archive):
    # Never update an existing user's program or uninstall registration as a test.
    require(
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "Silent installer tests are only supported on fresh GitHub-hosted Windows runners",
    )
    import winreg
    from check_windows import gui_startup

    # A previous per-user registration would invalidate both the test and its isolation.
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\io.github.zergling900.ailab3_is1"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key):
            raise RuntimeError("Refusing to replace an existing AILab installation")
    except FileNotFoundError:
        pass

    validate_archive(archive)
    setup = archive.with_name(NAME + ".exe")
    require(
        setup.with_suffix(".sha256").read_text("ascii").split() == [digest(setup), setup.name],
        "Installer digest mismatch",
    )
    with ZipFile(archive) as z:
        raw = z.read("AILab/manifest.json")
        items = json.loads(raw)["files"]
    flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    with tempfile.TemporaryDirectory(prefix="install-test-", ignore_cleanup_errors=True) as temp:
        base = Path(temp).resolve()
        folder = base / "测试 安装"
        subprocess.run([setup, *flags, f"/DIR={folder}"], check=True, timeout=120)
        uninstaller = next(folder.glob("unins*.exe"))
        try:
            require((folder / "manifest.json").read_bytes() == raw, "Manifest changed")
            for name, expected in items.items():
                require(digest(folder / name) == expected, "Unexpected installed file: " + name)
            gui_startup(folder, base)
            data = base / "工作区/desk.sqlite3"
            require(data.is_file(), "Missing synthetic research library")
            before = digest(data)
        finally:
            subprocess.run([uninstaller, *flags], check=True, timeout=120)
        require(not (folder / "AILab.exe").exists(), "Uninstall did not remove program")
        require(digest(data) == before, "Uninstall changed the synthetic library")
        test_upgrade(setup, base, flags)
        require(digest(data) == before, "Upgrade changed the synthetic library")
    print("PASS: per-user setup, installed contents, GUI, uninstall, separate library retained")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--test-ci", action="store_true", help="GitHub-hosted Windows only")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows x64 is required")
    (test_installer if args.test_ci else build)(args.archive.resolve())
