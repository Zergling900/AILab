"""Audit the final archive, even when cross-building. Never executes the target."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import stat
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from package_windows import LOADER_HASH, MODULES, VERSION, check_pe, dll_imports


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(path):
    with ZipFile(path) as z:
        names = z.namelist()
        require(all(i.orig_filename == i.filename for i in z.infolist()), "Normalized ZIP name")
        require(len(names) == len(set(x.casefold() for x in names)), "Duplicate ZIP entry")
        manifest = json.loads(z.read("AILab3/manifest.json"))
        require(
            (manifest["version"], manifest["platform"]) == (VERSION, "windows-x64"),
            "Inconsistent package version",
        )
        hashes = manifest["files"]
        require(
            set(names) == {"AILab3/manifest.json", *["AILab3/" + k for k in hashes]},
            "Package inventory mismatch",
        )
        required = {
            "AILab3.exe",
            "请先阅读.txt",
            "使用手册.txt",
            "开始使用.html",
            "Third-party notices.txt",
            "engine/python.exe",
            "engine/python313.dll",
            "engine/python313.zip",
            "engine/entry.pyc",
            "engine/python313._pth",
            "engine/_sqlite3.pyd",
            "engine/sqlite3.dll",
            "engine/_ssl.pyd",
            "engine/LICENSE.txt",
            "engine/pypdf/__init__.py",
            "engine/winpty/_winpty.cp313-win_amd64.pyd",
            "engine/winpty/conpty.dll",
            "engine/winpty/OpenConsole.exe",
            *["engine/ailab3/" + x + ".pyc" for x in MODULES],
        }
        require(required <= hashes.keys(), f"Missing files: {required - hashes.keys()}")
        require(
            z.read("AILab3/engine/python313._pth").splitlines() == [b"python313.zip", b"."],
            "Unisolated runtime",
        )
        imports = dll_imports(z.read("AILab3/AILab3.exe"))
        require("kernel32.dll" in imports, "Unexpected Windows executable")
        if "webview2loader.dll" in imports or "WebView2Loader.dll" in hashes:
            require(hashes.get("WebView2Loader.dll") == LOADER_HASH, "Missing WebView2 loader")
        roots = {
            "engine",
            "示例",
            "AILab3.exe",
            "WebView2Loader.dll",
            "请先阅读.txt",
            "使用手册.txt",
            "开始使用.html",
            "Third-party notices.txt",
        }
        private = {
            "aiscope.app",
            "aiscope.exe",
            "aiscope_fastcore",
            "aiscope_fastcore.exe",
            ".git",
            ".local",
            ".venv",
            "scratch",
            "projects",
            "node_modules",
            ".env",
            "auth.json",
            "credentials.json",
            "desk.sqlite3",
            "deepseek.key",
            ".ds_store",
        }
        for entry, expected in hashes.items():
            p = PurePosixPath(entry)
            require(
                not p.is_absolute()
                and ".." not in p.parts
                and "\\" not in entry
                and ":" not in entry
                and p.parts[0] in roots,
                f"Bad path: {entry}",
            )
            require(
                not private.intersection(i.lower() for i in p.parts)
                and not p.name.lower().endswith(
                    (
                        ".sqlite3",
                        ".sqlite",
                        ".db",
                        ".key",
                        ".pfx",
                        ".sqlite3-wal",
                        ".sqlite3-shm",
                        ".jsonl",
                        ".env",
                    )
                ),
                f"Unexpected data file: {entry}",
            )
            info = z.getinfo("AILab3/" + entry)
            require(not stat.S_ISLNK(info.external_attr >> 16), "Symbolic link in package")
            contents = z.read(info)
            require(hashlib.sha256(contents).hexdigest() == expected, f"Changed file: {entry}")
            if p.suffix.lower() in (".exe", ".dll", ".pyd"):
                check_pe(contents)
            if p.parts[:2] == ("engine", "ailab3") or p.name == "entry.pyc":
                require(
                    p.suffix == ".pyc" and contents[:4] == importlib.util.MAGIC_NUMBER,
                    f"Wrong CPython ABI: {entry}",
                )
            if p.name == "AILab3.exe" or p.suffix in (".pyc", ".txt"):
                home = str(Path.home())
                if len(home) > 4:
                    for codec in ("utf-8", "utf-16le"):
                        require(home.encode(codec) not in contents, f"Local home path in {entry}")
    print(
        f"PASS: Windows x64 package, {len(hashes)} verified files, isolated CPython and data checks"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    verify(parser.parse_args().archive)
