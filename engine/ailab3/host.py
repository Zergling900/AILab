"""Small host adapters. Keep private stdio, local locks and file guards on both OSes."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def data_home():
    override = os.environ.get("AILAB3_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path.home() / ".local/share"
    # This on-disk name predates the 0.8 rename. The original CLI also owns
    # a separate "AILab" directory. Never mix the two or silently open a blank lab.
    return (base / "AILab3").resolve()


def lock_workspace(stream):
    """The OS releases the lock when the stream/process closes, including after a crash."""
    if WINDOWS:
        import msvcrt

        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def linked(path):
    # is_symlink alone misses NTFS junctions and other reparse points.
    if not WINDOWS:
        return path.is_symlink()
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


def windows_name(part):
    """Conservative Windows component subset, also testable on a POSIX build host."""
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    stem = part.partition(".")[0].rstrip().upper()
    if not part or part.endswith((" ", ".")) or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in part):
        return False
    return stem not in reserved and not (
        len(stem) == 4 and stem[:3] in ("COM", "LPT") and stem[3] in "123456789¹²³"
    )


def _win_handle(path, directory):
    # OPEN_REPARSE_POINT examines the link itself. Directory handles deny
    # FILE_SHARE_DELETE until the last operation below the directory is done.
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create.restype = wintypes.HANDLE
    query = kernel.GetFileInformationByHandleEx
    query.argtypes = wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD
    query.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    flags = 0x00200000 | (0x02000000 if directory else 0)  # open reparse point, backup semantics
    handle = create(str(path), 0x80 if directory else 0x80000000, 3, None, 3, flags, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = (wintypes.DWORD * 2)()
        if not query(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):  # FileAttributeTagInfo
            raise ctypes.WinError(ctypes.get_last_error())
        if info[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT or bool(info[0] & 16) != directory:
            raise ValueError("不支持链接、联接点或特殊文件。")
        return handle, close
    except BaseException:
        close(handle)
        raise


@contextmanager
def parent_dir(root, path, create=False):
    """Anchor to an already validated relative path. Return a Path on Windows or a dir_fd."""
    parts = path.split("/")
    with ExitStack() as stack:
        if WINDOWS:
            if not all(windows_name(x) for x in parts):
                raise ValueError("文件名包含 Windows 不支持的字符或保留名称。")
            current = Path(root)
            for part in [None, *parts[:-1]]:
                if part is not None:
                    current /= part
                    if create:
                        current.mkdir(exist_ok=True)
                handle, release = _win_handle(current, True)
                stack.callback(release, handle)
            yield current, parts[-1]
        else:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(root, flags)
            stack.callback(os.close, fd)
            for part in parts[:-1]:
                if create:
                    try:
                        os.mkdir(part, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                fd = os.open(part, flags, dir_fd=fd)
                stack.callback(os.close, fd)
            yield fd, parts[-1]


def read_fd(name, parent=None):
    if not WINDOWS:
        return os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    import msvcrt

    path = parent / name if parent is not None else Path(name)
    if not windows_name(path.name):
        raise ValueError("不支持此 Windows 文件名。")
    handle, release = _win_handle(path, False)
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        release(handle)
        raise


def file_info(parent, name):
    if WINDOWS:
        path = parent / name
        if linked(path):
            raise ValueError("不能访问链接或联接点。")
        return path.lstat()
    return os.stat(name, dir_fd=parent, follow_symlinks=False)


def new_fd(parent, name):
    flags = os.O_CREAT | os.O_WRONLY | os.O_EXCL
    if WINDOWS:
        return os.open(parent / name, flags | os.O_BINARY, 0o600)
    return os.open(name, flags | os.O_NOFOLLOW, 0o600, dir_fd=parent)


def publish_file(parent, temp, name, *, replace):
    if WINDOWS:
        # Windows rename fails rather than replacing an existing destination.
        if replace:
            os.replace(parent / temp, parent / name)
        else:
            os.rename(parent / temp, parent / name)
    elif replace:
        os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
    else:
        os.link(temp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        os.unlink(temp, dir_fd=parent)


def stop_windows_tree(pid):
    taskkill = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
    return (
        subprocess.run(
            [str(taskkill), "/PID", str(int(pid)), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=NO_WINDOW,
            check=False,
        ).returncode
        == 0
    )
