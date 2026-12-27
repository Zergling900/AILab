"""Offline tests for both import routes, atomic selection and cross-application exchange."""

from pathlib import Path
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from ailab3 import themes
from ailab3.app import App

PALETTES = sorted((ROOT / "themes").glob("*/*.adatom-theme.json"))
REED = ROOT / "themes/examples/reed.adatom-theme.json"
BASE = json.loads(REED.read_text())
DARK = json.loads((ROOT / "themes/examples/amber.adatom-theme.json").read_text())


def draft(base, **kw):
    values = {k: base[k] for k in ("installed", "current", "readingSize", "editorSize")}
    return {**values, **kw}


class Format(unittest.TestCase):
    def test_release_assets_are_valid_unique_and_shareable(self):
        self.assertEqual(len(PALETTES), 6)
        items = [themes.parse(themes.file_bytes(path)) for path in PALETTES]
        self.assertEqual(len({p["id"] for p in items}), 6)
        for p in items:
            ratios = list(themes.ratios(p["colors"]))
            self.assertEqual(len(ratios), 10)
            self.assertGreaterEqual(min(x[2] for x in ratios), 4.5)
        for folder in ("builtin", "examples"):
            self.assertEqual(
                {p["mode"] for f, p in zip(PALETTES, items) if f.parent.name == folder},
                {"light", "dark"},
            )

    def test_manual_examples_match_the_shipped_files(self):
        md = (ROOT / "docs/THEMES.md").read_text()
        blocks = re.findall(r"```json\n(.*?)\n```", md, re.S)
        self.assertEqual([themes.parse(code) for code in blocks], [BASE, DARK])

    def test_valid_boundary_and_bom(self):
        minimum = {k: v for k, v in BASE.items() if k not in ("author", "radius", "readingFont")}
        self.assertEqual(themes.parse(json.dumps(minimum)), minimum)
        bounded = dict(
            BASE,
            author="海" * 64,
            name="😃" * 16,
            id="a." + "b" * 62,
            version="99999.01234.0",
            radius=3.0,
        )
        binary = b"\xef\xbb\xbf" + json.dumps(bounded, ensure_ascii=False).encode()
        self.assertEqual(themes.parse(binary.ljust(32768)), bounded)
        with self.assertRaisesRegex(ValueError, "32 KiB"):
            themes.parse(binary.ljust(32769))
        self.assertEqual(themes.validate(dict(BASE, radius=14))["radius"], 14)

    def test_deny_invalid_utf8_duplicate_keys_and_nonobjects(self):
        for raw in (
            b"",
            b"\xff",
            b"{}",
            None,
            "null",
            "[1]",
            "[" * 5000 + "]" * 5000,
            '{"id":1,"\\u0069d":2}',
            json.dumps(BASE).replace('"colors": {', '"colors": {"ink":"#abcdef",'),
        ):
            with self.subTest(raw=str(raw)[:40]), self.assertRaises(ValueError):
                themes.parse(raw)

    def test_refuse_unknown_fields_and_nonportable_values(self):
        for delta in (
            dict(schema="ailab.theme.v1"),
            dict(api=1),
            dict(url="file:///"),
            dict(css="*{}"),
            dict(id="adatom.day"),
            dict(id="proto"),
            dict(id="../test"),
            dict(id="a.1"),
            dict(id="A.a"),
            dict(id="a." + "b" * 63),
            dict(id="a.b\n"),
            dict(version="0.1"),
            dict(version="１.0.1"),
            dict(version="1.2.123456"),
            dict(author=""),
            dict(author="q" * 65),
            dict(name=" x"),
            dict(name="\ud800"),
            dict(name="bi\u202edi"),
            dict(author="<a>"),
            dict(name="x" * 33),
            dict(name="🐳" * 17),
            dict(mode="auto"),
            dict(mode="dark"),
            dict(radius=False),
            dict(radius=8.5),
            dict(radius=15),
            dict(radius=None),
            dict(readingFont="url(..)"),
            dict(readingFont=None),
            dict(colors=[]),
        ):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                themes.validate(dict(BASE, **delta))

    def test_each_pair_is_required(self):
        c = BASE["colors"]
        for key in c:
            with self.subTest(key=key):
                for value in ["#FFF", "#00000000", "red", "#FF00GG", "url(x)", 0, None]:
                    with self.assertRaises(ValueError):
                        themes.validate(dict(BASE, colors={**c, key: value}))
                with self.assertRaises(ValueError):
                    themes.validate(dict(BASE, colors={k: v for k, v in c.items() if k != key}))
        for key, value in (
            ("unknown", "#222222"),
            ("brand", c["surface"]),
            ("ink", c["quiet"]),
            ("onBrand", c["brand"]),
            ("tint", "#171717"),
            ("muted", "#747474"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                themes.validate(dict(BASE, colors={**c, key: value}))

    def test_no_rounding_before_enforcing_minimum_contrast(self):
        # This gray on white prints as 4.50 to two decimals, yet fails the unrounded threshold.
        colors = dict(
            BASE["colors"], surface="#FFFFFF", quiet="#FFFFFF", tint="#FFFFFF", muted="#78776f"
        )
        r = next(x[2] for x in themes.ratios(colors) if x[:2] == ("muted", "surface"))
        self.assertEqual(round(r, 2), 4.50)
        self.assertLess(r, 4.5)
        with self.assertRaises(ValueError):
            themes.validate(dict(BASE, colors=colors))


class Library(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app = App(self.root / "state")
        self.addCleanup(self.app.close)
        self.d = self.app.db
        self.call = self.app.call
        self.base = self.call("theme.catalog")

    def save(self, lib, **kw):
        return self.call("theme.save", {"draft": draft(lib, **kw), "revision": lib["revision"]})

    def test_preview_is_disposable_and_never_passes_as_a_workflow(self):
        for p in PALETTES:
            data = json.loads(p.read_text())
            f = self.root / "personal.JSON"
            f.write_text("\ufeff" + json.dumps(data))
            for route in ("plugin.preview", "theme.preview"):
                self.assertEqual(self.call(route, {"path": str(f)}), data)
            self.assertEqual(self.call("theme.preview", {"text": f.read_text()}), data)
        with self.assertRaises(ValueError):
            self.call("plugin.install", {"manifest": BASE})
        self.assertEqual(self.call("theme.catalog"), self.base)
        self.assertEqual(self.call("bootstrap")["plugins"], [])

    def test_save_does_not_change_research_or_model_context(self):
        t = self.d.tree()[0]["id"]
        self.d.post(t, "学者", "guide", "保持原文")
        member = self.d.members(t)[0]

        def snapshot():
            return (
                self.d.tree(),
                self.d.context(t, "读取证据", member),
                self.call("usage", {"topic": t}),
            )

        before = snapshot()
        for previous in ("light", "dark", "auto"):
            self.d.set_pref("theme", previous)
            self.assertEqual(self.call("theme.catalog")["current"], previous)
        library = self.call("theme.catalog")
        saved = self.save(
            library, installed=[BASE, DARK], current=BASE["id"], readingSize=20, editorSize=12
        )
        self.assertEqual(saved["installed"], [BASE, DARK])
        self.assertEqual(saved, self.call("theme.catalog"))
        self.assertNotEqual(saved["revision"], library["revision"])
        self.assertEqual(snapshot(), before)
        boot = self.call("bootstrap")
        self.assertNotIn("appearance", boot["settings"])
        self.assertNotIn(BASE["colors"]["brand"], json.dumps(boot))
        self.assertEqual(boot["settings"]["theme"], BASE["id"])
        self.assertEqual(self.save(saved, current="auto", installed=[])["installed"], [])

    def test_invalid_draft_or_stale_revision_is_atomic(self):
        saved = self.save(self.base, installed=[BASE], current=BASE["id"])
        with self.assertRaisesRegex(ValueError, "重新载入"):
            self.save(self.base, current="light")
        for kw in (
            dict(installed=[]),
            dict(current="other.none"),
            dict(installed=[BASE, BASE]),
            dict(installed=[BASE, {**DARK, "extra": 1}]),
            dict(installed=None),
            dict(current=[]),
            dict(readingSize=11),
            dict(readingSize=True),
            dict(editorSize=21),
            dict(editorSize="14"),
            dict(editorSize=14.5),
            dict(unknown=1),
        ):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.save(saved, **kw)
            self.assertEqual(self.call("theme.catalog"), saved)
        with self.assertRaises(ValueError):
            self.call("theme.save", {"draft": saved, "revision": saved["revision"]})

    def test_replacement_at_capacity_is_allowed(self):
        all24 = [dict(BASE, id="mine.p" + str(i)) for i in range(24)]
        saved = self.save(self.base, installed=all24, current="mine.p23")
        with self.assertRaises(ValueError):
            self.save(saved, installed=all24 + [DARK])
        newer = all24[:-1] + [dict(all24[-1], version="1.0.1")]
        self.assertEqual(self.save(saved, installed=newer)["installed"], newer)

    def test_bad_persistent_data_is_skipped_without_writing_on_read(self):
        def pref(k, v):
            self.d.run("INSERT OR REPLACE INTO preferences VALUES(?,?)", k, v)

        pref("theme", r'"\ud800"')
        pref("appearance", json.dumps({"installed": [DARK, BASE, [], BASE], "readingSize": 31}))
        before = self.d.all("SELECT * FROM preferences")
        safe = self.call("theme.catalog")
        json.dumps(self.call("bootstrap"), ensure_ascii=False).encode()
        self.assertEqual(safe["installed"], [DARK, BASE])
        self.assertEqual((safe["current"], safe["invalid"], safe["readingSize"]), ("auto", 4, 16))
        self.assertEqual(before, self.d.all("SELECT * FROM preferences"))
        pref("appearance", "[")
        pref("theme", "bad")
        safe = self.call("theme.catalog")
        self.assertEqual((safe["invalid"], safe["installed"], safe["current"]), (2, [], "auto"))

    def test_export_is_portable_private_and_never_overwrites(self):
        p = {"directory": str(self.root), "manifest": DARK}
        filename = self.call("theme.export", p)
        dest = self.root / filename
        self.assertEqual(themes.parse(dest.read_bytes()), DARK)
        if os.name == "posix":
            self.assertEqual(dest.stat().st_mode & 0o077, 0)
        dest.write_text("sentinel")
        with self.assertRaisesRegex(ValueError, "已存在"):
            self.call("theme.export", p)
        self.assertEqual(dest.read_text(), "sentinel")
        with self.assertRaises(ValueError):
            self.call("theme.export", {**p, "manifest": dict(BASE, id="../oops")})

    def test_import_refuses_links_fifo_and_excess(self):
        f = self.root / "too-big.json"
        f.write_bytes(b"0" * 32769)
        link = self.root / "link.json"
        fifo = self.root / "pipe.json"
        alias = self.root / "alias"
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(REED.parent), str(link))
            _winapi.CreateJunction(str(self.root), str(alias))
            fifo.mkdir()
        else:
            link.symlink_to(REED)
            os.mkfifo(fifo)
            alias.symlink_to(self.root)
        for path in (f, link, fifo, self.root, "relative.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.call("theme.preview", {"path": str(path)})
        with self.assertRaises((OSError, ValueError)):
            themes.export(str(alias), BASE)
        self.assertFalse(list(self.root.glob("ailab3.*")))
