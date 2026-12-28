"""Exercise the packaged engine protocol, PTY, file store and restart on fixtures only."""

import argparse
import base64
import json
import os
from pathlib import Path
import queue
import statistics
import subprocess
import sys
import tempfile
import threading
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "engine"))
from ailab3.store import Store


class Client:
    def __init__(self, exe, home):
        if exe and exe.name == "entry.pyc":
            command = [str(exe.with_name("python.exe")), "-I", "-B", "-X", "utf8", str(exe)]
        else:
            command = [str(exe)] if exe else [sys.executable, "-X", "utf8", str(root / "engine/entry.py")]
        # Never reuse a developer's credentials, active providers or working directory.
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP",
                                "TMPDIR", "PATH", "PATHEXT", "LANG", "LC_ALL"}}
        self.p = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=home,
            env={
                **env,
                "HOME": str(home),
                "USERPROFILE": str(home),
                "LOCALAPPDATA": str(home / "AppData" / "Local"),
                "APPDATA": str(home / "AppData" / "Roaming"),
                "AILAB3_HOME": str(home),
                "SHELL": "/bin/sh",
                "HISTFILE": "/dev/null",
                "ENV": "",
            },
        )
        self.out = queue.Queue()

        def dispatch():
            for raw in self.p.stdout:
                self.out.put(json.loads(raw))
            self.out.put({"fatal": True, "error": "End of stream"})

        threading.Thread(target=dispatch, daemon=True).start()
        self.terminal = bytearray()
        self.n = 0
        self.topic = ""

    def next(self):
        reply = self.out.get(timeout=25)
        if reply.get("fatal"):
            raise ValueError(reply["error"])
        if reply.get("event") == "pty":
            self.terminal.extend(base64.b64decode(reply["payload"]["data"]))
        return reply

    def call(self, method, **params):
        self.n += 1
        req = {"id": self.n, "method": method, "params": {"topic": self.topic, **params}}
        self.p.stdin.write(json.dumps(req).encode() + b"\n")
        self.p.stdin.flush()
        while True:
            obj = self.next()
            if obj.get("id") == self.n:
                if "error" in obj:
                    raise RuntimeError(obj["error"])
                return obj["value"]

    def close(self):
        self.p.stdin.close()
        assert self.p.wait(12) == 0
        self.p.stdout.close()


def main(exe, rows):
    with tempfile.TemporaryDirectory(prefix="station-check-") as temp:
        home = Path(temp)
        if rows:
            d = Store(home)
            t = d.tree()[0]["id"]
            with d.tx():
                d.c.executemany(
                    "INSERT INTO messages(topic,author,kind,body,ts) VALUES(?,?,?,?,?)",
                    (
                        (
                            t,
                            "样例",
                            "answer",
                            str(i) + " · " + "用于储存性能测试的合成记录。" * 14,
                            1000 + i,
                        )
                        for i in range(rows)
                    ),
                )
            d.close()
        start = time.monotonic()
        c = Client(exe, home)
        try:
            state = c.call("bootstrap")
            expected = "on" if rows else "ask"
            assert state["clientMode"] == c.call("setup.status")["mode"] == expected
            if not rows:
                assert not any(p["available"] for p in state["providers"].values())
                assert c.call("setup.skip")["mode"] == "offline"
            version = json.loads((root / "package.json").read_text())["version"]
            assert c.call("about")["version"] == version
            assert json.loads((root / "src-tauri/tauri.conf.json").read_text())["version"] == version
            assert Path(state["dataDir"]).samefile(home)
            c.topic = state["topics"][0]["id"]
            assert c.call("topic", compact=True)["count"] == rows
            last = c.call("messages")
            assert len(last["messages"]) == min(40, rows)
            print(
                f"{rows} rows: launch to first page incl. child extraction {(time.monotonic() - start) * 1000:.1f} ms"
            )
            times = []
            for _ in range(25):
                a = time.perf_counter()
                c.call("messages")
                times.append((time.perf_counter() - a) * 1000)
            print(f"Round trip median {statistics.median(times):.3f} ms")
            peer = Client(exe, home)
            try:
                assert "另一个" in peer.out.get(timeout=10)["error"]
                assert peer.p.wait(10) != 0
            finally:
                peer.p.stdin.close()
                peer.p.stdout.close()
            n = c.call("send", body="无需调用模型 123", note=True)
            assert c.call("messages", search="无需调用")["messages"][0]["id"] == n
            assert not c.call("usage")
            key = c.call("knowledge.add", category="decision", body="检查来源编号", sources=[n])
            who, peer = [p["id"] for p in c.call("topic", compact=True)["members"][:2]]
            v = c.call("memory.status")
            assert v["version"] == 1 and all(m["version"] is None for m in v["members"])
            c.call("memory.profile.save", body="合成共享偏好", version=0)
            empty = c.call("memory.memo", member=who)
            c.call("memory.memo.save", member=who, version=0, scope=empty["scope"], body="合成独立备忘")
            assert not c.call("memory.memo", member=peer)["body"]
            assert "合成" not in str(c.call("memory.status"))
            assert "合成独立备忘" not in str(c.call("bootstrap"))
            c.call(
                "file.write", path="case/test.xyz", text="2\nexample\nC 0 1 0\nO 2 1 0\n", hash="absent"
            )
            scene = c.call("scope.load", file={"path": "case/test.xyz"})
            assert scene["atoms"] == [[6, 0, 1, 0], [8, 2, 1, 0]]
            c.call(
                "plugin.install",
                manifest=c.call("plugin.preview", path=str(root / "plugins/verification.json")),
            )
            term = c.call("term.open", cols=80, rows=26)
            if os.name == "nt":
                # Check the final path segment without triggering a line wrap on deep CI paths.
                c.call("term.feed", data="echo test-15^3-ok & echo %CD:~-30% & echo done-3^21\r")
                marker = b"done-321"
            else:
                c.call("term.feed", data="printf 'test-%s-ok\\n' 153; pwd; stty size\r")
                marker = b"26 80"
            while marker not in c.terminal:
                event = c.next()
                if event.get("event") == "pty-exit":
                    raise RuntimeError(c.terminal.decode(errors="replace")[-600:])
            assert b"test-153-ok" in c.terminal
            assert ("/projects/" + c.topic).encode() in c.terminal.replace(b"\\", b"/")
            same = c.call("term.open", cols=92, rows=23)
            assert term["pid"] == same["pid"] and b"test-153-ok" in base64.b64decode(same["data"])
            c.call("term.feed", data="exit\r")
            while c.next().get("event") != "pty-exit":
                pass
            assert not c.call("status")["terminals"]
        finally:
            c.close()
        c = Client(exe, home)
        try:
            reboot = c.call("bootstrap")
            assert reboot["clientMode"] == ("on" if rows else "offline")
            c.topic = reboot["topics"][0]["id"]
            assert reboot["plugins"] and "error" not in reboot["plugins"][0]
            assert c.call("knowledge.list", limit=49)[0]["id"] == key
            assert c.call("memory.status")["version"] == 1
            assert c.call("memory.profile")["body"] == "合成共享偏好"
            assert c.call("memory.memo", member=who)["body"] == "合成独立备忘"
            assert not c.call("memory.memo", member=peer)["body"]
            assert not c.call("usage")
            assert c.call("messages")["messages"][-1]["id"] == n
            assert c.call("file.read", path="case/test.xyz")["text"].startswith("2\n")
            print(
                "PASS: first launch, exclusive writer, notes, query, evidence, memory, XYZ, extension, interactive PTY, reattach, restart"
            )
        finally:
            c.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--engine", type=Path)
    p.add_argument("--rows", type=int, default=0)
    args = p.parse_args()
    main(args.engine.resolve() if args.engine else None, args.rows)
