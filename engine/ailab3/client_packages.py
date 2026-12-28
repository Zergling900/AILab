"""Optional per-user clients. Only reviewed vendor artifacts, never remote install scripts."""

from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import host


@dataclass(frozen=True)
class Package:
    version: str
    url: str
    size: int
    digest: str
    entry: str
    archive: str = ""


# The versions and digests travel with the app, not with the network response.
# Sources and update procedure: docs/CLIENTS.md. Do not bundle any of these files.
_OPENAI = "https://github.com/openai/codex/releases/download/rust-v0.180.0/codex-package-"
_CLAUDE = "https://downloads.claude.ai/claude-code-releases/2.1.358/"
_GOOGLE = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/"
PACKAGES = {
    "mac-arm64": {
        "gpt": Package(
            "0.180.0",
            _OPENAI + "aarch64-apple-darwin.tar.gz",
            177929905,
            "5f97f7d00c22de7823bfd2da5561a0f76c444749b7b0917fd6ffaa33831934b1",
            "bin/codex",
            "codex",
        ),
        "claude": Package(
            "2.1.358",
            _CLAUDE + "darwin-arm64/claude",
            339743312,
            "82c0947e258f28cc8531d6d37fb367f06f2731c9bc06368a54038250c34b8d89",
            "claude",
        ),
        "gemini": Package(
            "1.6.4",
            _GOOGLE + "darwin-arm/cli_mac_arm64.tar.gz",
            113847356,
            "e250fdfbb7203499e66f1516668378a42695ce4500808cfc2bed571579c0f567"
            "d66fd7918c60782021685642cf4ac1ccb371f8785e5b3c69b6ea97b6b43c31e9",
            "agy",
            "agy",
        ),
    },
    "windows-x64": {
        "gpt": Package(
            "0.180.0",
            _OPENAI + "x86_64-pc-windows-msvc.tar.gz",
            209374184,
            "d2a45511115ca306fe7827d55e202af3ac25a200962a6ac4cdbb35a621dcfa8b",
            "bin/codex.exe",
            "codex",
        ),
        "claude": Package(
            "2.1.358",
            _CLAUDE + "win32-x64/claude.exe",
            328540832,
            "3aa9da6362ba934b2fd096415918aab8281aa8c9d0fd03341477de9fbfaf5454",
            "claude.exe",
        ),
        "gemini": Package(
            "1.6.4",
            _GOOGLE + "windows-x64/cli_windows_x64.exe",
            335365632,
            "23a63ac81eac53b55b62f41638b684a38c80a961a875999e71a14279e6e33858"
            "2264a270c1fa09871006522839c3af8dd1e22a980f14e6e6728c90fced14bb2c",
            "agy.exe",
        ),
    },
}


def target():
    arch = platform.machine().lower()
    if host.WINDOWS and arch in ("amd64", "x86_64"):
        return "windows-x64"
    if sys.platform == "darwin" and arch in ("arm64", "aarch64"):
        return "mac-arm64"
    return ""


def directory():
    # Never derive executable paths from an imported lab, a project or AILAB3_HOME.
    try:
        if host.WINDOWS:
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
        else:
            base = Path.home() / "Library/Application Support"
    except (RuntimeError, OSError):
        # A restricted Windows environment can omit both LOCALAPPDATA and
        # USERPROFILE. There is no safe per-user installation path then.
        return None
    return base / "AILab Clients" if base.is_absolute() else None


def installed(key):
    pkg = PACKAGES.get(target(), {}).get(key)
    if not pkg:
        return ""
    root = directory()
    if root is None:
        return ""
    exe = root / key / pkg.entry
    if not root.is_absolute() or not exe.is_file() or not os.access(exe, os.X_OK):
        return ""
    if any(host.linked(path) for path in (root, root / key, exe.parent, exe)):
        return ""
    return str(exe)


class InstallError(Exception):
    """Only messages from this class may be passed to the UI."""


def _open(url):
    import ssl
    from urllib.parse import urlsplit
    from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

    class ReleasesOnly(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            dest = urlsplit(newurl)
            if not (
                req.full_url.startswith(_OPENAI)
                and dest.scheme == "https"
                and dest.netloc == "release-assets.githubusercontent.com"
            ):
                raise InstallError("下载地址发生了意外跳转，已停止。请使用官方安装指南。")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    # The frozen Python cannot depend on the build host's Homebrew CA paths.
    ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem" if sys.platform == "darwin" else None)
    opener = build_opener(HTTPSHandler(context=ctx), ReleasesOnly())
    return opener.open(Request(url, headers={"User-Agent": "AILab-Installer/1"}), timeout=15)


def _check(cancel):
    if cancel.is_set():
        raise InterruptedError


def _download(pkg, dest, cancel, progress):
    progress("download", 0)
    digest = hashlib.sha512() if len(pkg.digest) == 128 else hashlib.sha256()
    total = 0
    deadline = time.monotonic() + 1800
    _check(cancel)
    with _open(pkg.url) as response, dest.open("xb") as sink:
        if response.status != 200 or response.headers.get("Content-Length", str(pkg.size)) != str(
            pkg.size
        ):
            raise InstallError("文件大小与发行记录不一致，已停止。请检查网络或查看官方指南。")
        # Prefer a single buffered read so slow connections don't have to fill
        # a whole chunk before the next cancellation or progress update.
        read = getattr(response, "read1", response.read)
        while True:
            _check(cancel)
            if time.monotonic() >= deadline:
                raise InstallError("下载超过 30 分钟，请检查网络后重试。")
            chunk = read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > pkg.size:
                raise InstallError("下载文件超过预定大小，已停止。")
            digest.update(chunk)
            sink.write(chunk)
            progress("download", total)
    progress("verify", total)
    if total != pkg.size or digest.hexdigest() != pkg.digest:
        raise InstallError("文件不完整或校验失败，已丢弃。请换用稳定网络后重试。")


def _unpack(pkg, source, folder, cancel):
    import tarfile

    # Never extract paths, links, permissions or devices supplied by the archive.
    # Copy the Codex package layout (including Windows sandbox helpers) by hand.
    invalid = "安装包结构异常，未安装。请使用官方安装指南。"
    total = 0
    with tarfile.open(source, "r|gz") as archive:
        for index, entry in enumerate(archive):
            _check(cancel)
            parts = entry.name.split("/")
            if (
                index >= 256
                or len(parts) > 8
                or any(
                    part in (".", "..")
                    or not re.fullmatch(r"[A-Za-z0-9_.+-]{1,100}", part)
                    or not host.windows_name(part)
                    for part in parts
                )
            ):
                raise InstallError(invalid)
            if pkg.archive == "agy" and entry.name == "antigravity":
                path = folder / pkg.entry
            elif pkg.archive == "codex" and (
                parts[0] in {"bin", "codex-path", "codex-resources"}
                or entry.name == "codex-package.json"
            ):
                path = folder.joinpath(*parts)
            else:
                raise InstallError(invalid)
            if entry.isdir():
                continue
            total += entry.size
            if not entry.isfile() or entry.size <= 0 or total > 1024**3:
                raise InstallError(invalid)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(entry) as data, path.open("xb") as out:
                while chunk := data.read(256 * 1024):
                    _check(cancel)
                    out.write(chunk)
            path.chmod(0o700 if entry.mode & 0o111 else 0o600)
    if not (folder / pkg.entry).is_file():
        raise InstallError(invalid)


def install(key, cancel, progress):
    """Stage and verify on the destination volume. Never replace a user installation."""
    pkg = PACKAGES.get(target(), {}).get(key)
    if not pkg:
        raise InstallError("此平台暂不支持内置下载，请按官方指南安装。")
    base = directory()
    if base is None or not base.is_absolute() or host.linked(base):
        raise InstallError("安装目录不可用，请检查用户目录或使用官方安装指南。")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = base / key

    def ensure_absent():
        if dest.exists() or host.linked(dest):
            raise InstallError("本机已有安装目录，未覆盖。请重新检测或使用官方安装指南。")

    ensure_absent()
    required = pkg.size + (1024**3 if pkg.archive else 0) + 64 * 1024**2
    if shutil.disk_usage(base).free < required:
        raise InstallError("本机磁盘可用空间不足，请预留至少 1.5 GB 再试。")
    _check(cancel)
    with tempfile.TemporaryDirectory(dir=base, prefix=".install-") as scratch:
        payload = Path(scratch) / "download"
        folder = Path(scratch) / "client"
        folder.mkdir(mode=0o700)
        _download(pkg, payload, cancel, progress)
        _check(cancel)
        progress("install", pkg.size)
        if pkg.archive:
            _unpack(pkg, payload, folder, cancel)
        else:
            payload.rename(folder / pkg.entry)
        (folder / pkg.entry).chmod(0o700)
        _check(cancel)
        ensure_absent()
        folder.rename(dest)
