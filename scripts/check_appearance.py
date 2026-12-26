"""Round-trip public examples in a throwaway desk, optionally through Adatom's TypeScript module."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from check_broker import Client, root


def exchange(repo, items):
    # Opt-in only. Run a trusted checkout's parser against theme data, never an application profile.
    js = r"""
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
const adapter=await import(pathToFileURL(process.argv[1]).href)
const { defaults, parseTheme, install, loadPrefs, activeTheme, applyTheme }=adapter
let prefs=defaults
const returned=[]
for(const source of JSON.parse(readFileSync(0,'utf8'))){
  const expected=JSON.parse(source)
  const parsed=parseTheme(source)
  prefs=loadPrefs(JSON.stringify(install(prefs,parsed)))
  const active=activeTheme(prefs,parsed.mode==='light')
  assert.deepEqual(active,expected)
  const css=new Map()
  const el={dataset:{}, style:{setProperty:(k,v)=>css.set(k,v)}}
  applyTheme(el,prefs,false)
  assert.equal(el.dataset.appearance,expected.mode)
  assert.equal(el.dataset.theme,expected.id)
  for(const [k,v] of Object.entries(expected.colors)){
    assert.equal(css.get('--'+(k==='onBrand'?'on-brand':k)),v)
  }
  assert.equal(css.get('--radius'),(expected.radius??7)+'px')
  for (const key of ['readingSize','editorSize']) assert.equal(prefs[key],defaults[key])
  returned.push(active)
}
process.stdout.write(JSON.stringify(returned))
"""
    return json.loads(
        subprocess.run(
            ["node", "--input-type=module", "-e", js, str(repo / "src/themes.ts")],
            input=json.dumps(items).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=20,
        ).stdout
    )


def main(exe, repo):
    assets = sorted((root / "themes").glob("*/*.adatom-theme.json"))
    raw = [p.read_text() for p in assets]
    if repo:
        guide = (repo / "docs/THEMES.md").read_text()
        examples = re.findall(r"```json\n(.*?)\n```", guide, re.S)
        assert len(examples) >= 2, "Missing Adatom light/dark examples"
        raw.extend(json.dumps(v, ensure_ascii=False) for v in exchange(repo, examples))
    with tempfile.TemporaryDirectory(prefix="theme-roundtrip-") as temp:
        base = Path(temp).resolve()
        home = base / "scratch"
        home.mkdir()
        c = Client(exe, home)
        try:
            c.topic = c.call("bootstrap")["topics"][0]["id"]
            initial = c.call("theme.catalog")
            exported = []
            palettes = []
            for i, s in enumerate(raw):
                palette = c.call("theme.preview", text=s)
                assert palette == json.loads(s)
                source = base / f"example-{i}.json"
                source.write_text("\ufeff" + s)
                assert c.call("plugin.preview", path=str(source)) == palette
                name = c.call("theme.export", directory=str(base), manifest=palette)
                out = base / name
                assert c.call("theme.preview", path=str(out)) == palette
                palettes.append(palette)
                exported.append(out.read_text())
            assert c.call("theme.catalog") == initial
            if repo:
                returned = exchange(repo, exported)
                assert returned == palettes
                for value in returned:
                    assert c.call("theme.preview", text=json.dumps(value)) == value
            proposal = {
                "current": palettes[-1]["id"],
                "installed": palettes,
                "readingSize": 19,
                "editorSize": 12,
            }
            saved = c.call("theme.save", draft=proposal, revision=initial["revision"])
            assert saved["invalid"] == 0 and all(saved[k] == v for k, v in proposal.items())
        finally:
            c.close()
        other = Client(exe, home)
        try:
            state = other.call("bootstrap")
            other.topic = state["topics"][0]["id"]
            assert other.call("theme.catalog") == saved
            assert "appearance" not in state["settings"] and not state["plugins"]
            assert not other.call("usage")
        finally:
            other.close()
        print(
            f"PASS: {len(palettes)} palettes, both import routes, export and restart, "
            f"Adatom={'verified' if repo else 'not requested'}, no model calls"
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--engine", type=Path, help="Optional packaged engine executable")
    cli.add_argument(
        "--adatom", type=Path, help="Trusted Adatom checkout (executes src/themes.ts in Node 24)"
    )
    args = cli.parse_args()
    main(args.engine.resolve() if args.engine else None, args.adatom.resolve() if args.adatom else None)
