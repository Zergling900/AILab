"""Optional local quota snapshot. Keep only utilization and reset times."""

import json
import os
import shutil
import datetime as dt
import subprocess
import threading
import time
import math
from . import host


def parse(rows, now):
    names = {
        "codex": "gpt",
        "claude": "claude",
        "gemini": "gemini",
        "antigravity": "gemini",
        "deepseek": "deepseek",
    }
    result = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("error"):
            continue
        key = names.get(row.get("provider"))
        usage = row.get("usage")
        if not key or not isinstance(usage, dict):
            continue
        windows = [usage.get(k) for k in ("primary", "secondary", "tertiary")]
        if key == "gemini":
            gm = [
                e.get("window")
                for e in usage.get("extraRateWindows") or []
                if isinstance(e, dict) and "gemini" in str(e.get("title", "")).lower()
            ]
            if gm:
                windows = gm
        valid = []
        for w in windows:
            if (
                not isinstance(w, dict)
                or type(w.get("usedPercent")) not in (float, int)
                or not math.isfinite(w["usedPercent"])
            ):
                continue
            try:
                reset = dt.datetime.fromisoformat(w["resetsAt"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, AttributeError, TypeError):
                reset = None
            if reset and reset <= now:
                continue
            valid.append(
                dict(
                    pct=max(0, min(100, round(w["usedPercent"], 1))),
                    minutes=w.get("windowMinutes"),
                    reset=reset,
                )
            )
        if valid and (key not in result or row["provider"] == "antigravity"):
            result[key] = valid
    return result


class Quota:
    def __init__(self):
        self.data = {}
        self.stamp = 0
        self.lock = threading.Lock()

    def refresh(self):
        with self.lock:
            if time.time() - self.stamp < 120:
                return self.snapshot()
            path = shutil.which("codexbar.exe" if host.WINDOWS else "codexbar") or next(
                (
                    p
                    for p in [
                        "/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI",
                        "/opt/homebrew/bin/codexbar",
                        "/usr/local/bin/codexbar",
                    ]
                    if not host.WINDOWS and os.path.isfile(p)
                ),
                None,
            )
            if not path:
                raise ValueError("未安装 CodexBar。仍可查看本地用量。")
            try:
                p = subprocess.run([path, "usage", "--json"], capture_output=True, timeout=32,
                                   creationflags=host.NO_WINDOW)
                parsed = parse(json.loads(p.stdout), time.time())
            except (ValueError, OSError, subprocess.TimeoutExpired):
                parsed = {}
            if not parsed:
                raise ValueError("暂时读不到最新额度，本地用量可用。")
            self.data, self.stamp = parsed, time.time()
            return self.snapshot()

    def snapshot(self):
        return {"data": self.data, "at": self.stamp}

    def check(self, key, limit):
        if not limit or key == "deepseek":
            return
        if time.time() - self.stamp >= 180:
            self.refresh()
        usable = [w for w in self.data.get(key, []) if not w["reset"] or w["reset"] > time.time()]
        if not usable:
            raise ValueError("已启用订阅额度保护，但暂时没有有效读数。请刷新额度。")
        if any(w["pct"] >= limit for w in usable):
            raise ValueError("达到您设定的订阅用量上限，本次未调用。")
