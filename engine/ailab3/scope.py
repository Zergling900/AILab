"""Built-in trajectory viewer with an optional device-local companion."""

from pathlib import Path
import json
import math
import os
import subprocess
import sys

from . import host
from .work import listing, local_name


def manifest():
    if host.WINDOWS:
        home = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        home = Path.home() / "Library/Application Support"
    else:
        home = Path.home() / ".local/share"
    return home / "ResearchTools" / "trajectory.json"


def extension():
    """No PATH search, project-level overrides, arguments or automatic discovery."""
    path = manifest()
    try:
        if not path.is_absolute() or not path.is_file() or host.linked(path) or host.linked(path.parent):
            return None
        if not host.WINDOWS and (path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o022):
            return None
        with path.open("rb") as f:
            data = f.read(8193)
        if len(data) > 8192:
            return None
        spec = json.loads(data.decode("utf-8"))
        if (
            not isinstance(spec, dict)
            or type(spec.get("version")) is not int
            or spec["version"] != 1
            or spec.keys() - {"version", "label", "application", "parser", "samples"}
        ):
            return None
        label = spec.get("label")
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 32 or not label.isprintable():
            return None

        def local(key, directory=False):
            value = spec.get(key)
            if not isinstance(value, str) or not value or value.startswith(("//", "\\")):
                return None
            p = Path(value)
            if not p.is_absolute() or ".." in p.parts or host.linked(p):
                return None
            if directory:
                return p if p.is_dir() else None
            if host.WINDOWS and p.suffix.lower() != ".exe":
                return None
            if p.is_file() and os.access(p, os.X_OK):
                return p
            return None

        mac = sys.platform == "darwin"
        app = local("application", mac)
        if not app or (
            mac and (app.suffix.lower() != ".app" or not (app / "Contents/Info.plist").is_file())
        ):
            return None
        return {
            "label": label.strip(),
            "app": app,
            "parser": local("parser"),
            "samples": local("samples", True),
        }
    except (ValueError, OSError, RecursionError):
        return None


def companion():
    spec = extension()
    return spec["label"] if spec else None


def parser():
    return (extension() or {}).get("parser")


def samples():
    return (extension() or {}).get("samples")


def catalogue(room):
    result = []
    for base, sample in ((room, False), (samples(), True)):
        if base:
            for row in listing(base, limit=1800):
                if row["path"].lower().endswith((".md3", ".cube", ".cub", ".xyz")):
                    result.append({**row, "sample": sample})
                if len(result) >= 180:
                    break
    return {"files": result, "parser": bool(parser()), "companion": companion()}


def resolve(room, which):
    if which.get("external"):
        path = Path(which["external"])
        if not path.is_absolute() or host.linked(path):
            raise ValueError("请选择一个普通数据文件。")
    else:
        base = samples() if which.get("sample") else room
        if not base:
            raise ValueError("未连接本机示例目录。")
        path = base / local_name(which.get("path"))
        if not path.resolve().is_relative_to(base.resolve()):
            raise ValueError("超出数据目录。")
    if not path.is_file() or path.suffix.lower() not in (".md3", ".cube", ".cub", ".xyz"):
        raise ValueError("仅支持 MD3、CUBE、XYZ 常规文件。")
    return path


def xyz(path, frame):
    symbols = (
        "X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U"
    ).split()
    number = 0
    atoms = []
    box = None
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("此文件较大，请用外部程序打开。")
    with path.open(encoding="utf-8") as f:
        while line := f.readline():
            if not line.strip():
                continue
            n = int(line)
            if not 0 < n <= 50000:
                raise ValueError("不支持的原子数。")
            label = f.readline().strip()
            if number == frame:
                comment = label
            if path.suffix.lower() == ".md3":
                cell = f.readline().split()
                if number == frame and cell[:1] == ["BOX"] and len(cell) >= 10:
                    box = {
                        "hasBox": True,
                        "origin": [0, 0, 0],
                        **{c: list(map(float, cell[1 + 3 * i : 4 + 3 * i])) for i, c in enumerate("abc")},
                    }
            for _ in range(n):
                line = f.readline()
                if not line:
                    raise ValueError("轨迹不完整。")
                if number == frame:
                    a, x, y, z, *_ = line.split()
                    k = symbols.index(a) if a in symbols else int(a) if a.isdigit() else 0
                    coords = [float(x), float(y), float(z)]
                    if not all(math.isfinite(v) and abs(v) < 1e8 for v in coords):
                        raise ValueError("无效的原子坐标。")
                    atoms.append([k, *coords])
            number += 1
    if box and not all(math.isfinite(v) for axis in "abc" for v in box[axis]):
        raise ValueError("无效的晶胞参数。")
    if not atoms:
        raise ValueError("未找到所选帧。")
    return dict(
        type="xyz",
        atoms=atoms,
        atomCount=len(atoms),
        frameCount=number,
        frameIndex=frame,
        box=box,
        comment=comment,
        bonds=[],
    )


def view(room, which, frame=0, cutoff=3.0, native=False):
    path = resolve(room, which)
    if native:
        spec = extension()
        if not spec:
            raise ValueError("此设备没有配置外部轨迹程序。")
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/open", "-a", str(spec["app"]), str(path)], check=True, timeout=20)
        else:
            subprocess.Popen(
                [str(spec["app"]), str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=host.NO_WINDOW,
            )
        return True
    frame = int(frame)
    cutoff = float(cutoff)
    if not 0 <= frame <= 10000000 or not 0.01 <= cutoff <= 8:
        raise ValueError("帧或截断半径无效。")
    exe = parser()
    cube = path.suffix.lower() in (".cube", ".cub")
    if path.suffix.lower() == ".xyz" or (not exe and not cube):
        return xyz(path, frame)
    if not exe:
        raise ValueError("CUBE 预览需要在本机扩展中配置解析器。")
    args = ["cube", str(path), "--max-grid", "48"] if cube else ["md3", str(path), "--frame", str(frame)]
    p = subprocess.run(
        [exe, *args, "--cutoff", str(cutoff)],
        timeout=35,
        capture_output=True,
        creationflags=host.NO_WINDOW,
    )
    if p.returncode or len(p.stdout) > 24 * 1024 * 1024:
        raise ValueError("外部解析器无法预览此文件。")
    value = json.loads(p.stdout)
    if not isinstance(value, dict) or not value.get("atoms") or value.get("error"):
        raise ValueError("所选数据没有可显示的原子。")
    try:
        json.dumps(value, allow_nan=False)
    except ValueError as e:
        raise ValueError("解析结果包含无效数值。") from e
    value.pop("path", None)
    return value
