"""One-shot macOS decoders. Only bytes from the explicit source enter their stdin."""

from pathlib import Path
import subprocess
import sys
import os
import tempfile

SCRIPTS = {"pdf": "pdf_text.swift", "share": "share_reader.swift"}


def run_reader(kind, data):
    name = "ailab3-" + kind
    if getattr(sys, "frozen", False):
        command = [str(Path(sys.executable).parent / name)]
    else:
        script = Path(__file__).resolve().parents[1] / SCRIPTS[kind]
        reader = script.parent.parent / ".local" / name
        if reader.is_file() and reader.stat().st_mtime_ns >= script.stat().st_mtime_ns:
            command = [str(reader)]
        else:
            command = ["/usr/bin/swift", str(script)]
    with tempfile.TemporaryDirectory(prefix="ailab3-reader-") as tmp:
        # Never pass the engine's API credentials, other environment settings or workspace path.
        env = {
            "TMPDIR": tmp,
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": os.environ.get("HOME", tmp),
            "LANG": "en_US.UTF-8",
        }
        return subprocess.run(command, input=data, capture_output=True, timeout=28, env=env, cwd=tmp)
