"""Exercise a trusted release made by this checkout. Never run a third-party ZIP.

Windows exercises the included interpreter, broker, native terminal, and optionally WebView2.
Other hosts can test only the portable .pyc modules and PDF backend on local CPython 3.13.
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from package_windows import ROOT, VERSION, digest
from verify_package import require, verify


def isolated_env(temp):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "SYSTEMDRIVE",
            "COMSPEC",
            "TEMP",
            "TMP",
            "TMPDIR",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "PROGRAMW6432",
            "COMMONPROGRAMFILES",
            "PROGRAMDATA",
            "PATH",
            "PATHEXT",
            "LANG",
            "LC_ALL",
        }
    }
    env.update(
        HOME=str(temp),
        USERPROFILE=str(temp),
        AILAB3_HOME=str(temp / "工作区"),
        LOCALAPPDATA=str(temp / "Local"),
        APPDATA=str(temp / "Roaming"),
        PYTHONUTF8="1",
        WEBVIEW2_USER_DATA_FOLDER=str(temp / "webview"),
    )
    for key in ("LOCALAPPDATA", "APPDATA", "WEBVIEW2_USER_DATA_FOLDER"):
        Path(env[key]).mkdir(exist_ok=True)
    return env


def portable(folder, temp):
    from check_imports import pdf_fixture

    (temp / "fixture.pdf").write_bytes(pdf_fixture())
    # -I excludes PYTHONPATH and the working directory. No source engine in this process.
    program = """
import importlib, os, sys
from pathlib import Path
engine = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(engine))
from ailab3 import win_terminal
sys.modules["ailab3.terminal"] = win_terminal  # on macOS only, no terminal is created
from ailab3 import app, readers, host
import pypdf
assert Path(app.__file__) == engine / "ailab3/app.pyc"
assert Path(pypdf.__file__) == engine / "pypdf/__init__.py"
assert readers.pdf_pages(Path("fixture.pdf").read_bytes()) == ["first-pdf-marker","second-pdf-marker"]
home = host.data_home()
lab = app.App(home)
try:
    assert lab.call("about")["version"] == sys.argv[2]
    first = lab.call("bootstrap")
    assert first["clientMode"] == "ask" and not any(p["available"] for p in first["providers"].values())
    assert lab.call("setup.status")["mode"] == "ask"
    assert lab.call("setup.skip")["mode"] == "offline"
    topics = first["topics"]
    assert len(topics) == 1 and not lab.call("usage")
    params = {"topic": topics[0]["id"]}
    assert lab.call("topic", params)["count"] == 0
    lab.call("send", dict(params, note=True, body="测试笔记 ΔE"))
    params["path"] = "计算 01/笔记.txt"
    lab.call("file.write", dict(params, text="七点三", hash="absent"))
    for filename in ("verification.json", "studio.evidence.json", "adatom-evidence.json"):
        plugin = lab.call("plugin.preview", {"path": str(engine.parent / "示例" / filename)})
        assert plugin["id"] + ".json" == filename
finally:
    lab.close()
lab = app.App(home)
try:
    assert lab.call("bootstrap")["clientMode"] == "offline"
    assert lab.call("file.read", params)["text"] == "七点三"
    assert lab.call("messages", params)["messages"][-1]["body"] == "测试笔记 ΔE"
    assert not lab.call("usage")
finally:
    lab.close()
"""
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", program, str(folder / "engine"), VERSION],
        check=True,
        timeout=45,
        cwd=temp,
        env=isolated_env(temp),
    )
    print(
        "PASS: extracted bytecode, setup, PDF, plugin, Unicode, file, restart, no calls. "
        "Host CPython only. No Windows process was run."
    )


def gui_startup(folder, temp):
    # Only the frontend's first topic request creates the first 20-hex project folder.
    env = isolated_env(temp)
    data = Path(env["AILAB3_HOME"])
    require(not data.exists(), "GUI test requires a new data directory")
    log = temp / "desktop-startup.log"
    env["RUST_BACKTRACE"] = "1"
    with log.open("wb") as output:
        proc = subprocess.Popen(
            [str(folder / "AILab.exe")], cwd=folder, env=env, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT,
        )

    def check_alive():
        code = proc.poll()
        if code is not None:
            raise RuntimeError(
                f"Windows desktop exited with {code} (0x{code & 0xFFFFFFFF:08X}). "
                f"Engine initialized: {(data / 'desk.sqlite3').exists()}. "
                + log.read_bytes()[-4096:].decode("utf-8", errors="replace")
            )

    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            check_alive()
            if any(
                p.is_dir() and re.fullmatch(r"[a-f0-9]{20}", p.name)
                for p in (data / "projects").glob("*")
            ):
                db = sqlite3.connect((data / "desk.sqlite3").as_uri() + "?mode=ro", uri=True)
                try:
                    require(
                        db.execute("SELECT count(*) FROM calls").fetchone() == (0,),
                        "GUI called a model before user action",
                    )
                finally:
                    db.close()
                time.sleep(1)
                check_alive()
                if b"System tray unavailable" in log.read_bytes():
                    print("Notification area unavailable. Close exits this desktop session.")
                from resident_smoke import verify_resident

                verify_resident(proc, folder / "AILab.exe", env)
                print("PASS: WebView2 frontend requested its first topic, no calls")
                return
            time.sleep(0.25)
        raise RuntimeError("No initial topic request from WebView2 within 60 s")
    finally:
        if proc.poll() is None:
            subprocess.run(
                [
                    str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                    "/T",
                    "/F",
                    "/PID",
                    str(proc.pid),
                ],
                timeout=15,
                check=False,
            )
        proc.wait(15)


def check(archive, gui=False):
    require(
        sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 13),
        "Run on CPython 3.13",
    )
    require(not gui or os.name == "nt", "GUI test requires Windows")
    require(not sys.flags.optimize, "Test assertions must be enabled")
    expected = archive.with_suffix(".sha256").read_text(encoding="ascii").split()
    require(expected == [digest(archive), archive.name], "Archive checksum mismatch")
    verify(archive)
    with tempfile.TemporaryDirectory(prefix="lab test 中文 ", ignore_cleanup_errors=True) as tmp:
        temp = Path(tmp).resolve()
        with ZipFile(archive) as z:
            z.extractall(temp)
        folder = temp / "AILab"
        if os.name != "nt":
            portable(folder, temp)
            return
        entry = folder / "engine/entry.pyc"
        for script in ["check_broker.py", "check_imports.py", "check_appearance.py"]:
            subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-B",
                    str(ROOT / "scripts" / script),
                    "--engine",
                    str(entry),
                ],
                check=True,
                timeout=180,
                cwd=ROOT,
            )
        if gui:
            gui_startup(folder, temp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--gui", action="store_true", help="Windows only, requires WebView2")
    args = parser.parse_args()
    check(args.archive.resolve(), args.gui)
