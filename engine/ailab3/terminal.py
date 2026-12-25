"""Interactive POSIX terminals, only routable from the human interface."""

import base64
import select
import fcntl
import os
import pty
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path


def shell_child():
    if os.getsid(0) != os.getpid():
        os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    for k in list(os.environ):
        if k.startswith(("_PYI_", "PYINSTALLER_")):
            os.environ.pop(k)
    sh = os.environ.get("SHELL", "")
    if not os.path.isabs(sh) or not os.access(sh, os.X_OK):
        sh = "/bin/zsh" if sys.platform == "darwin" else "/bin/bash"
    os.execv(sh, [sh, "-i"])


def resize(fd, cols=80, rows=25):
    fcntl.ioctl(
        fd,
        termios.TIOCSWINSZ,
        struct.pack("HHHH", max(2, min(160, int(rows))), max(10, min(400, int(cols))), 0, 0),
    )


def b64(data):
    return base64.b64encode(data).decode("ascii")


class Terms:
    def __init__(self, publish):
        self.sessions = {}
        self.lock = threading.RLock()
        self.publish = publish

    def open(self, tid, cwd, cols, rows):
        with self.lock:
            if tid not in self.sessions:
                if len(self.sessions) >= 6:
                    raise ValueError("已有 6 个活动终端，请先退出不用的会话。")
                # Reuse the running bundle. A second onefile extractor would become
                # the session leader instead of the shell that owns this PTY.
                master, slave = pty.openpty()
                os.set_blocking(master, False)
                args = [sys.executable]
                if not getattr(sys, "frozen", False):
                    args.append(str(Path(__file__).parents[1] / "entry.py"))
                args.append("--terminal-child")
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith(("PYINSTALLER_", "AILAB3_"))
                    and k
                    not in (
                        "DEEPSEEK_API_KEY",
                        "GEMINI_API_KEY",
                        "OPENAI_API_KEY",
                        "ANTHROPIC_API_KEY",
                        "PYTHONPATH",
                        "PYTHONHOME",
                        "DYLD_LIBRARY_PATH",
                        "LD_LIBRARY_PATH",
                    )
                }
                env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor", "HISTFILE": "/dev/null"})
                try:
                    resize(slave, cols, rows)
                    p = subprocess.Popen(
                        args,
                        stdin=slave,
                        stdout=slave,
                        stderr=slave,
                        cwd=cwd,
                        close_fds=True,
                        start_new_session=True,
                        env=env,
                    )
                except Exception:
                    os.close(master)
                    raise
                finally:
                    os.close(slave)
                entry = self.sessions[tid] = {"fd": master, "p": p, "seq": 0, "tail": bytearray()}
                threading.Thread(target=self.read, args=(tid, entry), daemon=True).start()
            e = self.sessions[tid]
            resize(e["fd"], cols, rows)
            return {"seq": e["seq"], "data": b64(e["tail"]), "pid": e["p"].pid}

    def read(self, tid, e):
        fd = e["fd"]
        try:
            while True:
                select.select([fd], [], [])
                try:
                    chunk = os.read(fd, 8192)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                with self.lock:
                    e["seq"] += 1
                    e["tail"].extend(chunk)
                    if len(e["tail"]) > 65536:
                        del e["tail"][:-65536]
                    seq = e["seq"]
                self.publish("pty", {"topic": tid, "seq": seq, "pid": e["p"].pid, "data": b64(chunk)})
        except OSError:
            pass
        finally:
            with self.lock:
                if self.sessions.get(tid) is e:
                    self.sessions.pop(tid)
                os.close(fd)
            try:
                e["p"].wait(2)
            except subprocess.TimeoutExpired:
                e["p"].terminate()
            self.publish("pty-exit", {"topic": tid, "pid": e["p"].pid})

    def feed(self, tid, data=None, cols=None, rows=None):
        with self.lock:
            e = self.sessions.get(tid)
            if not e:
                raise ValueError("此终端已退出。")
            if data is None:
                resize(e["fd"], cols, rows)
                return
            raw = data.encode()
            if len(raw) > 65536:
                raise ValueError("本次粘贴超过 64 KB。")
            # Writers must not block the reader's lock under high output.
            fd = os.dup(e["fd"])
        deadline = time.monotonic() + 2
        try:
            while raw:
                if not select.select([], [fd], [], max(0, deadline - time.monotonic()))[1]:
                    raise ValueError("终端暂未接收全部输入，请检查终端状态。")
                try:
                    raw = raw[os.write(fd, raw) :]
                except BlockingIOError:
                    continue
        finally:
            os.close(fd)

    def stop(self, tid):
        with self.lock:
            e = self.sessions.get(tid)
            if e and e["p"].poll() is None:
                try:
                    group = os.tcgetpgrp(e["fd"])
                    if group > 1 and group != os.getpgrp():
                        os.killpg(group, signal.SIGHUP)
                    os.killpg(e["p"].pid, signal.SIGHUP)
                except OSError:
                    pass

    def close(self):
        for tid in list(self.sessions):
            self.stop(tid)
