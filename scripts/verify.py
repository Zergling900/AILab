"""Local and CI entry point. Synthetic tests only. No login, API key or publishing step."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "src-tauri/Cargo.toml"
TARGET = "x86_64-pc-windows-msvc"


def run(*args):
    exe = shutil.which(str(args[0]))
    if not exe:
        raise SystemExit(f"Missing {args[0]}. See docs/DEVELOPMENT.md")
    print(">", *args, flush=True)
    subprocess.run([exe, *args[1:]], check=True, cwd=ROOT)


def python(script, *args):
    run(sys.executable, "-B", "-X", "utf8", "scripts/" + script, *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", action="store_true", help="also build and test the native app")
    parser.add_argument(
        "--gui", action="store_true", help="Windows only, start the packaged WebView2 app"
    )
    parser.add_argument(
        "--offline", action="store_true", help="require existing Cargo and Windows caches"
    )
    parser.add_argument(
        "--installer", action="store_true", help="also build a DMG or Windows per-user installer"
    )
    parser.add_argument("--out", type=Path, help="new distribution output folder")
    args = parser.parse_args()
    if (
        sys.version_info[:2] != (3, 13)
        or sys.implementation.name != "cpython"
        or sys.flags.optimize
    ):
        parser.error("Use CPython 3.13 without -O.")
    win = sys.platform == "win32"
    if not win and sys.platform != "darwin":
        parser.error("Use a Windows x64 or macOS build host.")
    if args.gui and not (win and args.package):
        parser.error("--gui requires --package on Windows.")
    if args.installer and not args.package:
        parser.error("--installer requires --package.")
    out = (args.out or ROOT / "out" / ("windows" if win else "macos")).resolve()
    os.environ.update(
        PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", AILAB3_TEST_PYTHON=sys.executable
    )
    if args.offline:
        os.environ["CARGO_NET_OFFLINE"] = "true"
    if win:
        if sys.maxsize <= 2**32:
            parser.error("Use x64 Python.")
        # Do not embed a build account's name or checkout path in a release binary.
        flags = os.environ.get("CARGO_ENCODED_RUSTFLAGS", "").split("\x1f")
        flags = [f for f in flags if f]
        flags.extend(
            [f"--remap-path-prefix={ROOT}=project", f"--remap-path-prefix={Path.home()}=builder"]
        )
        os.environ["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags)
    run("pnpm", "test")
    run("pnpm", "build")
    run("cargo", "fmt", "--manifest-path", MANIFEST, "--check")
    compile_flags = [
        "--release",
        "--locked",
        "--features",
        "tauri/custom-protocol",
        "--manifest-path",
        MANIFEST,
    ]
    if win:
        compile_flags += ["--target", TARGET]
    run("cargo", "test", *compile_flags)
    if not args.package:
        python("check_memory.py")
        for script in ("check_broker.py", "check_imports.py", "check_appearance.py"):
            python(script)
        return
    if not win:
        run("bash", "scripts/build-macos.sh")
        if args.installer:
            python("package_macos.py", "--out", str(out))
        return
    from package_windows import STEM

    python("check_memory.py")
    run("cargo", "build", *compile_flags)
    target_dir = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "src-tauri/target"))
    exe = target_dir / TARGET / "release/ailab3.exe"
    python(
        "package_windows.py",
        "--exe",
        str(exe),
        "--out",
        str(out),
        *(["--offline"] if args.offline else []),
    )
    python("check_windows.py", str(out / (STEM + ".zip")), *(["--gui"] if args.gui else []))
    if args.installer:
        python("installer_windows.py", str(out / (STEM + ".zip")))


if __name__ == "__main__":
    main()
