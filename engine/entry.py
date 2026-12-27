"""Private stdio broker. No socket or HTTP listener."""

from __future__ import annotations
import concurrent.futures
import json
import os
import sys
import threading
import traceback


def main():
    if sys.argv[1:] == ["--terminal-child"]:
        from ailab3.terminal import shell_child

        shell_child()
    if sys.argv[1:] in (["--read-pdf"], ["--read-share"]):
        from ailab3.readers import reader_child

        return reader_child(sys.argv[1].removeprefix("--read-"))
    os.umask(0o077)
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    from ailab3.app import App
    from ailab3.providers import redact
    from ailab3.store import encode

    write = threading.Lock()

    def send(record):
        raw = encode(record).encode() + b"\n"
        with write:
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()

    def publish(event, payload):
        try:
            send({"event": event, "payload": payload})
        except (BrokenPipeError, OSError):
            pass

    from ailab3.host import data_home, lock_workspace

    home = data_home()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (home / ".engine.lock").open("a+")
    try:
        lock_workspace(lock)
    except (BlockingIOError, PermissionError):
        send({"error": "已有另一个 AILab3 实例打开了此数据目录。", "fatal": True})
        return 1
    try:
        app = App(home, publish)
    except Exception as e:
        send({"error": redact(e), "fatal": True})
        return 1

    def handle(q):
        ident = q["id"]
        try:
            value = app.call(q["method"], q.get("params"))
            send({"id": ident, "value": value})
        except Exception as exc:
            if os.environ.get("AILAB3_DEBUG") == "1":
                traceback.print_exc(file=sys.stderr)
            send({"id": ident, "error": redact(exc) or "操作失败，原始数据仍保留。"})

    pool = concurrent.futures.ThreadPoolExecutor(5, thread_name_prefix="rpc")
    io = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="pty")
    try:
        for line in sys.stdin.buffer:
            if len(line) > 2_000_000:
                continue
            try:
                request = json.loads(line)
                if request.get("method") == "shutdown":
                    break
                if "id" not in request:
                    continue
                handler = io if request.get("method", "").startswith("term.") else pool
                handler.submit(handle, request)
            except (ValueError, TypeError, AttributeError):
                continue
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        io.shutdown(wait=True, cancel_futures=True)
        app.close()
        lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
