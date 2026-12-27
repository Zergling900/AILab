"""Windows ConPTY for the human terminal. No listener and no cmd /c string interpolation."""

import base64
import os
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path

from . import host


def dimensions(cols, rows):
    return max(10, min(400, int(cols))), max(2, min(160, int(rows)))


def environment():
    clean = {
        k: v
        for k, v in os.environ.items()
        if not (
            k.upper().startswith(("AILAB3_", "_PYI_", "PYINSTALLER_"))
            or k.upper()
            in {
                "DEEPSEEK_API_KEY",
                "GEMINI_API_KEY",
                "GOOGLE_API_KEY",
                "OPENAI_API_KEY",
                "ANTHROPIC_API_KEY",
                "ANTHROPIC_AUTH_TOKEN",
                "PYTHONHOME",
                "PYTHONPATH",
            }
        )
    }
    clean.update(TERM="xterm-256color", COLORTERM="truecolor")
    return "\0".join(f"{key}={clean[key]}" for key in sorted(clean, key=str.upper)) + "\0"


def spawn(cwd, cols, rows):
    # Use the binding directly: the optional PtyProcess wrapper opens a TCP listener.
    from winpty import PTY, Backend

    shell = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    pty = PTY(cols, rows, backend=Backend.ConPTY)
    pty.spawn(str(shell), cmdline=" /d", cwd=str(cwd), env=environment())
    if not pty.pid:
        raise RuntimeError("无法打开 Windows 终端。")
    return pty


def encoded(raw):
    return base64.b64encode(raw).decode("ascii")


class Terms:
    def __init__(self, publish):
        self.publish = publish
        self.sessions = {}
        self.lock = threading.RLock()

    def open(self, tid, cwd, cols, rows):
        size = dimensions(cols, rows)
        with self.lock:
            e = self.sessions.get(tid)
            if e is None:
                if len(self.sessions) >= 6:
                    raise ValueError("已有 6 个活动终端，请先退出不用的会话。")
                try:
                    p = spawn(cwd, *size)
                except ImportError as exc:
                    raise ValueError("Windows 终端组件未安装，请完整解压应用。") from exc
                e = self.sessions[tid] = dict(pty=p, pid=p.pid, seq=0, tail=bytearray())
                threading.Thread(target=self.read, args=(tid, e), daemon=True).start()
            else:
                e["pty"].set_size(*size)
            return dict(seq=e["seq"], pid=e["pid"], data=encoded(e["tail"]))

    def read(self, tid, e):
        p = e["pty"]
        try:
            while True:
                try:
                    text = p.read(blocking=True)
                except Exception:  # Winpty reports the closed console as an exception.
                    break
                if text:
                    chunk = text.encode("utf-8", "replace")
                    with self.lock:
                        e["tail"].extend(chunk)
                        del e["tail"][:-65536]
                        e["seq"] += 1
                        seq = e["seq"]
                    self.publish("pty", dict(topic=tid, seq=seq, pid=e["pid"], data=encoded(chunk)))
                elif p.iseof() or not p.isalive():
                    break
                else:
                    time.sleep(0.025)
        finally:
            with self.lock:
                if self.sessions.get(tid) is e:
                    self.sessions.pop(tid)
            self.publish("pty-exit", dict(topic=tid, pid=e["pid"]))

    def feed(self, tid, data=None, cols=None, rows=None):
        with self.lock:
            e = self.sessions.get(tid)
            if not e:
                raise ValueError("此终端已退出。")
        if data is None:
            e["pty"].set_size(*dimensions(cols, rows))
        elif not isinstance(data, str) or len(data.encode()) > 65536:
            raise ValueError("本次粘贴超过 64 KB。")
        else:
            e["pty"].write(data)

    def stop(self, tid):
        with self.lock:
            e = self.sessions.get(tid)
        if e:
            p = e["pty"]
            with suppress(OSError, subprocess.TimeoutExpired):
                if p.isalive():
                    host.stop_windows_tree(e["pid"])
            with suppress(Exception):
                p.cancel_io()

    def close(self):
        for tid in list(self.sessions):
            self.stop(tid)
