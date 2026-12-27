"""On-demand AIScope bridge. Never writes preferences or opens a file without a user request."""

from . import host
from pathlib import Path
import os
import json
import shutil
import subprocess
import sys
from .work import listing, local_name


def parser():
    command = "aiscope_fastcore.exe" if host.WINDOWS else "aiscope_fastcore"
    bins = [os.environ.get("AISCOPE_FASTCORE"), shutil.which(command)]
    for folder in (".gemini", ".claude", ".codex", ".antigravity"):
        for nested in ("config", ""):
            bins.append(Path.home() / folder / nested / "plugins/aiscope/bin" / command)
    for p in (Path("/Applications"), Path.home() / "Applications"):
        for sub in ("Resources/bin", "MacOS", "Resources"):
            bins.append(p / "AIScope.app/Contents" / sub / "aiscope_fastcore")
    return next(
        (
            str(p)
            for p in bins
            if p and Path(p).is_absolute() and os.access(p, os.X_OK) and Path(p).is_file()
            and (not host.WINDOWS or Path(p).suffix.lower() == ".exe")
        ),
        None,
    )


def samples():
    if host.WINDOWS:
        return None
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        base = folder / "AIScope.app/Contents/Resources/docs/samples"
        if base.is_dir():
            return base
    return None


def catalogue(room):
    result = []
    for base, sample in ((room, False), (samples(), True)):
        if base:
            for row in listing(base, limit=1800):
                if row["path"].lower().endswith((".md3", ".cube", ".cub", ".xyz")):
                    result.append({**row, "sample": sample})
                if len(result) >= 180:
                    break
    return {"files": result, "parser": bool(parser())}


def resolve(room, which):
    if which.get("external"):
        path = Path(which["external"])
        if not path.is_absolute() or host.linked(path):
            raise ValueError("请选择一个普通数据文件。")
    else:
        base = samples() if which.get("sample") else room
        if not base:
            raise ValueError("未安装 AIScope 示例。")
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
        raise ValueError("此文件较大，请用 AIScope 原生程序打开。")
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
                        **{
                            c: list(map(float, cell[1 + 3 * i : 4 + 3 * i])) for i, c in enumerate("abc")
                        },
                    }
            for _ in range(n):
                line = f.readline()
                if not line:
                    raise ValueError("轨迹不完整。")
                if number == frame:
                    a, x, y, z, *_ = line.split()
                    k = symbols.index(a) if a in symbols else int(a) if a.isdigit() else 0
                    atoms.append([k, float(x), float(y), float(z)])
            number += 1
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
        if sys.platform != "darwin":
            raise ValueError("此系统尚未连接原生 AIScope。")
        subprocess.run(["open", "-a", "AIScope", str(path)], check=True)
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
        raise ValueError("请安装 AIScope 的 aiscope_fastcore 解析器，或使用原生程序打开。")
    args = ["cube", str(path), "--max-grid", "48"] if cube else ["md3", str(path), "--frame", str(frame)]
    p = subprocess.run([exe, *args, "--cutoff", str(cutoff)], timeout=35, capture_output=True,
                       creationflags=host.NO_WINDOW)
    if p.returncode or len(p.stdout) > 24 * 1024 * 1024:
        raise ValueError("AIScope 无法在侧栏解析此文件，请用原生程序确认。")
    value = json.loads(p.stdout)
    if not isinstance(value, dict) or not value.get("atoms") or value.get("error"):
        raise ValueError("所选数据没有可显示的原子。")
    value.pop("path", None)
    return value
