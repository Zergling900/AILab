"""Collect notices from installed dependency manifests, without including local paths."""

import json
import subprocess
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def npm_dependencies():
    pending = [
        (ROOT, name)
        for name in json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["dependencies"]
    ]
    seen = set()
    modules = (ROOT / "node_modules").resolve()
    while pending:
        base, name = pending.pop()
        path = None
        for parent in [base, *base.parents]:
            if parent != ROOT and not parent.is_relative_to(modules):
                break
            directory = parent / "node_modules" / name
            if (directory / "package.json").is_file():
                path = directory.resolve()
                break
        if path is None:
            continue
        if path in seen or not path.is_relative_to(modules) or not (path / "package.json").exists():
            continue
        seen.add(path)
        data = json.loads((path / "package.json").read_text(encoding="utf-8"))
        pending.extend((path, item) for item in data.get("dependencies", {}))
        yield path, data["name"], data["version"], data.get("license", ""), "npm"


def rust_dependencies(target):
    meta = subprocess.check_output(
        [
            "cargo",
            "metadata",
            "--format-version",
            "1",
            "--locked",
            "--offline",
            "--filter-platform",
            target,
            "--manifest-path",
            str(ROOT / "src-tauri/Cargo.toml"),
        ],
        cwd=ROOT,
    )
    for crate in json.loads(meta)["packages"]:
        if (crate["source"] or "").startswith("registry+"):
            yield (
                Path(crate["manifest_path"]).parent,
                crate["name"],
                crate["version"],
                crate["license"],
                "crates.io",
            )


def mac_runtime():
    locations = [Path(sysconfig.get_path("stdlib")), Path(sys.base_prefix)]
    python = next((p / "LICENSE.txt" for p in locations if (p / "LICENSE.txt").is_file()), None)
    pi = distribution("pyinstaller")
    copying = next((pi.locate_file(p) for p in pi.files or [] if p.name == "COPYING.txt"), None)
    if not python or not copying:
        raise RuntimeError("Missing CPython or PyInstaller license in this build environment")
    return (
        f"CPython {sys.version.split()[0]}\n{python.read_text(encoding='utf-8')}\n\n"
        f"PyInstaller {pi.version}\n{copying.read_text(encoding='utf-8')}"
    )


def generate(output, target):
    inventory = []
    texts = {}
    mpl_sources = []
    for path, name, version, license_name, source in sorted(
        [*npm_dependencies(), *rust_dependencies(target)], key=lambda row: (row[4], row[1], row[2])
    ):
        key = f"{source}  {name} {version}"
        if source == "crates.io" and "MPL-2.0" in (license_name or ""):
            mpl_sources.append(f"https://crates.io/crates/{name}/{version}")
        inventory.append(f"{key}  {license_name or ''}")
        for item in sorted(path.iterdir()):
            if (
                not item.name.lower().startswith(("license", "licence", "notice", "copying"))
                or item.is_symlink()
                or not item.is_file()
                or item.stat().st_size > 250000
            ):
                continue
            body = item.read_text(encoding="utf-8", errors="replace").strip()
            if body:
                texts.setdefault(body, []).append(key + " / " + item.name)
    if not any(line.startswith("npm  react ") for line in inventory):
        raise RuntimeError("Run pnpm install --frozen-lockfile before packaging.")
    is_mac = target.endswith("-apple-darwin")
    runtime = (
        "CPython and PyInstaller notices follow below. macOS provides WebKit and PDFKit.\n"
        if is_mac
        else "Python and the Windows wheels have additional notices under engine/.\n"
        "Microsoft Edge WebView2 runtime is provided by the operating environment.\n"
    )
    header = (
        "AILab | Third-party software\n"
        "Dependency inventory and upstream notices. Includes some build-time components.\n"
        f"{runtime}"
        "Rust crate sources: https://crates.io/crates/<name>/<version>\n"
        "Frontend package sources: https://www.npmjs.com/package/<name>/v/<version>\n\n"
    )
    blocks = ["\n".join(labels) + "\n\n" + text for text, labels in texts.items()]
    if is_mac:
        blocks.insert(0, mac_runtime())
    blocks.insert(
        0,
        "Optional external interoperability, not bundled: AIScope by Atsushi M. Ito.\n"
        "https://github.com/atsushi-m-ito/AIScope\n"
        "This independent integration does not imply endorsement.\n"
        "Upstream notices for reference only, not a license for AILab:\n\n"
        + (ROOT / "docs/licenses/AIScope.txt").read_text(encoding="utf-8"),
    )
    if mpl_sources:
        blocks.insert(
            0,
            "Source for MPL-2.0 components is available under the MPL at these URLs:\n"
            + "\n".join(mpl_sources),
        )
    original = (ROOT / "LICENSE").read_text(encoding="utf-8").strip()
    output.write_text(
        "AILab | Original work\n\n"
        + original
        + "\n\n---\n\n"
        + header
        + "\n".join(inventory)
        + "\n\n"
        + "\n\n---\n\n".join(blocks),
        encoding="utf-8",
    )
