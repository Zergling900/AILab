"""Create a self-contained x64 folder from a release exe and hash-pinned inputs.

Run with CPython 3.13. No Git checkout, credentials, or user profiles in the ZIP.
The same script supports a native MSVC build and an isolated GNU/LLVM cross-build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import py_compile
import re
import shutil
import struct
import sys
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
PYTHON = "3.13.17"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_HASH = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
WHEELS = {
    "pypdf": "https://files.pythonhosted.org/packages/22/9e/d1dfa9f3fe72390050fff365c34137aab93f9d46771046fdd33ba0281ada/pypdf-7.4.2-py3-none-any.whl",
    "pywinpty": "https://files.pythonhosted.org/packages/44/45/d6fbce17940d8ed00d59d5fb5add752996a17e8018914f69fffc8a23209b/pywinpty-3.1.2-cp313-cp313-win_amd64.whl",
}
# webview2-com-sys 0.39.1. MSVC links its static loader by default.
LOADER_HASH = "86545b66cdb0603bc26b626fb9ad610cb6e71f28d468f5ea66df23b03dda96d5"
STEM = f"AILab3-{VERSION}-windows-x64"
# A positive list prevents a forgotten local experiment in engine/ from being shared.
MODULES = """__init__ app chat host import_files intake knowledge legacy memory packet
plugins providers quota readers scope shares store themes transcripts win_terminal work""".split()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dependencies():
    yield PYTHON_URL, PYTHON_HASH
    requirements = (ROOT / "requirements-windows.txt").read_text(encoding="utf-8")
    for name, url in WHEELS.items():
        match = re.search(
            rf"^{name}==([\d.]+)[^\n]*--hash=sha256:([a-f0-9]{{64}})$", requirements, re.M
        )
        if not match or f"/{name}-{match[1]}-" not in url:
            raise ValueError(f"{name} wheel differs from the pinned requirements")
        yield url, match[2]


def fetch(cache, url, expected, offline):
    path = cache / url.rsplit("/", 1)[1]
    if not path.exists():
        if offline:
            raise FileNotFoundError(f"Missing offline input: {path.name}")
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / "download"
            with urllib.request.urlopen(url, timeout=90) as response, part.open("wb") as f:
                shutil.copyfileobj(response, f)
            if digest(part) != expected:
                raise ValueError("Checksum mismatch: " + path.name)
            part.replace(path)
    if path.is_symlink() or digest(path) != expected:
        raise ValueError("Invalid cached input: " + path.name)
    return path


def check_pe(contents):
    if len(contents) < 64 or contents[:2] != b"MZ":
        raise ValueError("Expected a Windows x64 executable")
    offset = struct.unpack_from("<I", contents, 60)[0]
    if contents[offset : offset + 6] != b"PE\0\0\x64\x86":
        raise ValueError("Expected AMD64 machine type")
    return offset


def dll_imports(contents):
    """Read PE32+ imports. A string literal is not necessarily a runtime dependency."""
    pe = check_pe(contents)
    count = struct.unpack_from("<H", contents, pe + 6)[0]
    header_size = struct.unpack_from("<H", contents, pe + 20)[0]
    header = pe + 24
    if header_size < 128 or contents[header : header + 2] != b"\x0b\x02":
        raise ValueError("Missing PE32+ header")
    sections = [
        struct.unpack_from("<IIII", contents, header + header_size + 40 * i + 8)
        for i in range(count)
    ]

    def file_offset(address):
        for _, start, raw_size, offset in sections:
            if start <= address < start + raw_size:
                return offset + address - start
        raise ValueError("Malformed PE import address")

    directory, size = struct.unpack_from("<II", contents, header + 120)
    if not directory:
        return set()
    base = file_offset(directory)
    imports = set()
    for offset in range(base, base + min(size, 65536), 20):
        name = struct.unpack_from("<I", contents, offset + 12)[0]
        if not name:
            return imports
        addr = file_offset(name)
        end = contents.index(b"\0", addr, addr + 260)
        imports.add(contents[addr:end].decode("ascii").lower())
    raise ValueError("Unterminated PE import list")


def unpack(path, destination):
    with ZipFile(path) as archive:
        for info in archive.infolist():
            member = PurePosixPath(info.filename)
            if (
                info.orig_filename != info.filename
                or member.is_absolute()
                or ".." in member.parts
                or re.search(r"[\\:]", info.filename)
            ):
                raise ValueError("Unsafe archive entry")
            if info.is_dir() or "tests" in member.parts or member.suffix in (".cat", ".pyi"):
                continue
            target = destination / member
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as f:
                f.write(archive.read(info))


def copy_code(engine):
    module_dir = engine / "ailab3"
    module_dir.mkdir()
    for file in ["entry.py", *["ailab3/" + name + ".py" for name in MODULES]]:
        source = ROOT / "engine" / file
        if source.is_symlink():
            raise ValueError("Refusing symlink in engine: " + file)
        py_compile.compile(
            str(source),
            cfile=str(engine / (file + "c")),
            dfile="engine/" + file,
            doraise=True,
            invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
        )


def text_copy(src, dest):
    # Plain text is directly readable in Notepad.
    dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8-sig", newline="\r\n")


def assemble(args, folder):
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 13):
        raise ValueError("Build with CPython 3.13 to match the embedded interpreter")
    exe = args.exe.read_bytes()
    imports = dll_imports(exe)
    (folder / "AILab3.exe").write_bytes(exe)
    if "webview2loader.dll" in imports and args.loader is None:
        raise ValueError("Dynamic WebView2Loader.dll required. Supply --loader for GNU builds.")
    if args.loader:
        if digest(args.loader) != LOADER_HASH:
            raise ValueError("Unexpected WebView2Loader.dll")
        shutil.copyfile(args.loader, folder / "WebView2Loader.dll")
    engine = folder / "engine"
    engine.mkdir()
    for url, checksum in dependencies():
        unpack(fetch(args.cache, url, checksum, args.offline), engine)
    (engine / "python313._pth").write_bytes(b"python313.zip\r\n.\r\n")
    copy_code(engine)
    from guide import render

    (folder / "开始使用.html").write_text(render(), encoding="utf-8")
    text_copy(ROOT / "docs/WINDOWS.md", folder / "请先阅读.txt")
    text_copy(ROOT / "docs/USER_GUIDE.md", folder / "使用手册.txt")
    samples = folder / "示例"
    samples.mkdir()
    for name in [
        "plugins/verification.json",
        "themes/examples/reed.adatom-theme.json",
        "docs/examples/adatom-demo.csv",
        "docs/examples/adatom-demo.md",
    ]:
        shutil.copyfile(ROOT / name, samples / Path(name).name)
    from notices import generate

    generate(folder / "Third-party notices.txt", args.target)
    items = {
        p.relative_to(folder).as_posix(): digest(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "version": VERSION,
                "platform": "windows-x64",
                "target": args.target,
                "python": PYTHON,
                "files": items,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def package(args):
    args.out.mkdir(exist_ok=True, parents=True)
    archive = args.out / (STEM + ".zip")
    if archive.exists() or archive.with_suffix(".sha256").exists():
        raise FileExistsError("Choose a new --out directory to keep the earlier build")
    with tempfile.TemporaryDirectory(prefix="ailab3-package-", dir=args.out) as temp:
        root = Path(temp)
        folder = root / "AILab3"
        folder.mkdir()
        assemble(args, folder)
        zipped = root / archive.name
        with ZipFile(zipped, "x", compression=ZIP_DEFLATED, compresslevel=7) as z:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(root).as_posix())
        from verify_package import verify

        verify(zipped)
        zipped.replace(archive)
    checksum = digest(archive)
    archive.with_suffix(".sha256").write_text(f"{checksum}  {archive.name}\n", encoding="ascii")
    print(archive, checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--loader", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "out")
    parser.add_argument("--cache", type=Path, default=ROOT / ".local/windows-packages")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--target",
        default="x86_64-pc-windows-msvc",
        choices=["x86_64-pc-windows-msvc", "x86_64-pc-windows-gnullvm"],
    )
    package(parser.parse_args())
