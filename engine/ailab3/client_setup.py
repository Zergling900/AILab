"""Human-only setup. No CLI subprocess is started by detection or installation."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from urllib.error import URLError

from . import client_packages as packages
from . import host, providers
from .store import encode

# Status and browser sign-in only. No prompts, terminal input or credential output.
AUTH = {
    "gpt": (("login", "status"), ("login",)),
    "claude": (("auth", "status"), ("auth", "login")),
    "gemini": (("login", "--status"), ("login",)),
}


def _account(key, exe, login, cancelled):
    cmd = providers.native_command([exe, *AUTH[key][int(login)]])
    env = {
        k: v for k, v in providers.client_environment().items() if not k.upper().startswith("AILAB3_")
    }
    with (
        tempfile.TemporaryDirectory(prefix="ailab-login-") as scratch,
        subprocess.Popen(
            cmd,
            cwd=scratch,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=not host.WINDOWS,
            creationflags=host.NO_WINDOW,
        ) as process,
    ):
        deadline = time.monotonic() + (300 if login else 20)
        while process.poll() is None:
            if cancelled.wait(0.2):
                providers.stop_process(process)
                raise InterruptedError
            if time.monotonic() >= deadline:
                providers.stop_process(process)
                raise packages.InstallError("等待客户端超时，请重试或查看官方登录指南。")
        return process.returncode == 0


class ClientSetup:
    def __init__(self, db, publish):
        self.db = db
        self.publish = publish
        self.lock = threading.RLock()
        self.cancelled = threading.Event()
        self.worker = None
        self.jobs = {}
        self.mode = db.preference("clientMode")
        if self.mode not in ("offline", "on"):
            # Upgrades with real work keep the old detection behavior. A blank
            # 0.8.1 workspace (or only failed attempts) still gets a welcome.
            used = db.one(
                "SELECT 1 FROM messages WHERE kind IN ('answer','skip','note','archive') LIMIT 1"
            )
            self.mode = "on" if used else "ask"
        self.profiles = providers.providers(detect=self.mode == "on")

    def _remember(self, mode):
        self.db.run("INSERT OR REPLACE INTO preferences VALUES(?,?)", "clientMode", encode(mode))
        self.mode = mode

    def refresh(self):
        with self.lock:
            self._require_idle()
            profiles = providers.providers()
            self._remember("on")
            self.profiles = profiles
            self.jobs.clear()
            return profiles

    def status(self):
        with self.lock:
            target = packages.target()
            return {
                "mode": self.mode,
                "platform": target,
                "busy": self.worker is not None,
                "stopping": self.worker is not None and self.cancelled.is_set(),
                "packages": {
                    k: {"size": v.size, "version": v.version}
                    for k, v in packages.PACKAGES.get(target, {}).items()
                },
                "jobs": dict(self.jobs),
                "found": {
                    k: p["available"] or self.jobs.get(k, {}).get("stage") == "ready"
                    for k, p in self.profiles.items()
                },
            }

    def _require_idle(self):
        if self.worker is not None:
            raise ValueError("请等待当前客户端操作结束。")

    def call(self, method, data):
        with self.lock:
            if method == "setup.status":
                return self.status()
            if method == "setup.cancel":
                self.cancelled.set()
                return self.status()
            self._require_idle()
            if method == "setup.skip" and self.mode == "ask":
                self._remember("offline")
                return self.status()
            if self.mode != "on":
                raise ValueError("请先检测本机客户端。")
            if method == "setup.install":
                keys = data.get("providers")
                if not isinstance(keys, list) or not 1 <= len(keys) <= len(AUTH):
                    raise ValueError("请选择要安装的客户端。")
            elif method in ("setup.check", "setup.login"):
                keys = [data.get("provider")]
            else:
                raise ValueError("未知客户端操作。")
            if any(type(k) is not str or k not in AUTH for k in keys) or len(set(keys)) != len(keys):
                raise ValueError("客户端选择无效。")
            for key in keys:
                if method == "setup.install":
                    if key not in packages.PACKAGES.get(packages.target(), {}):
                        raise ValueError("此平台暂不支持内置下载。")
                    if self.profiles[key]["available"] or providers.executable(key):
                        raise ValueError("已找到客户端，请重新检测。不会重复安装。")
                    name = {"gpt": "CODEX", "claude": "CLAUDE", "gemini": "AGY"}[key]
                    if host.WINDOWS and os.getenv("AILAB3_" + name):
                        raise ValueError("请先检查自定义的客户端路径 AILAB3_" + name + "。")
                elif not self.profiles[key]["available"]:
                    raise ValueError("请先检测或安装客户端。")
            self.cancelled.clear()
            stage = {"setup.install": "queued", "setup.check": "checking", "setup.login": "login"}[
                method
            ]
            for key in keys:
                self.jobs[key] = {"stage": stage}
            self.worker = threading.Thread(
                target=self._run, args=(method, tuple(keys)), daemon=True, name="client-setup"
            )
            self.publish("setup-activity", {"busy": True})
            self.worker.start()
            return self.status()

    def _mark(self, key, stage, received=0, error=""):
        with self.lock:
            self.jobs[key] = {"stage": stage, "received": received, "error": error}

    def _one(self, method, key):
        if self.cancelled.is_set():
            raise InterruptedError
        exe = providers.executable(key)
        if method == "setup.install":
            if not exe:
                packages.install(key, self.cancelled, lambda stage, n: self._mark(key, stage, n))
            if not providers.executable(key):
                raise packages.InstallError("未找到已下载的客户端，请检查系统保护提示并重新检测。")
            self._mark(key, "ready")
            return
        if not exe:
            raise packages.InstallError("客户端已移动，请重新检测。")
        login = method == "setup.login"
        ok = _account(key, exe, login, self.cancelled)
        if self.cancelled.is_set():
            raise InterruptedError
        if login and ok:
            self._mark(key, "checking")
            ok = _account(key, exe, False, self.cancelled)
        if ok:
            self._mark(key, "signedIn")
        elif login:
            raise packages.InstallError("未确认登录成功。请重试，或按官方指南登录后重新检查。")
        else:
            self._mark(key, "signIn")

    def _run(self, method, keys):
        try:
            for key in keys:
                try:
                    self._one(method, key)
                except InterruptedError:
                    self._mark(key, "cancelled")
                except packages.InstallError as exc:
                    self._mark(key, "error", error=str(exc))
                except (TimeoutError, URLError):
                    self._mark(key, "error", error="无法连接官方下载站点。请检查网络或使用官方指南。")
                except Exception:  # noqa: BLE001 - contain each job and sanitize failures at the UI boundary
                    # In particular never return OAuth URLs, command output or filesystem paths.
                    reason = (
                        "安装失败。请检查磁盘空间与系统权限，或查看官方指南。"
                        if method == "setup.install"
                        else "无法运行客户端。请重新检测，或按官方指南检查安装。"
                    )
                    self._mark(key, "error", error=reason)
        finally:
            with self.lock:
                try:
                    self.profiles = providers.providers()
                finally:
                    self.worker = None
                    self.publish("setup-activity", {"busy": False})
                    self.publish("sync", {})

    def close(self):
        with self.lock:
            self.cancelled.set()
            worker = self.worker
        if worker:
            worker.join(timeout=3)
