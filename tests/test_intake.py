"""Only synthetic files and mocked network readers. No user profile or online session."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from ailab3 import import_files, shares
from ailab3.app import App

EXAMPLE = "https://chatgpt.com/share/demo0000"
Q = {"role": "user", "content": "先看活化能。"}
A = {"role": "assistant", "content": "检查势垒 0.78 eV。"}
CHAT = {"title": "样本一", "messages": [Q, A]}


class IntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = App(self.root / "state", invoke=lambda *_: self.fail("no model"))
        self.d = self.app.db
        self.addCleanup(self.app.close)

    def preview(self, *paths, **params):
        if paths:
            params["paths"] = [str(p) for p in paths]
        return self.app.call("import.preview", params)

    def save(self, r, title="测试课题"):
        return self.app.call("import.commit", {"title": title, "token": r["token"]})["id"]

    def file(self, name, data):
        p = self.root / name
        p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        return p

    def rows(self, tid):
        return self.d.page(tid)["messages"]

    def test_preview_not_a_write_then_archive_only(self):
        text = "你说：\n讨论一下\nChatGPT 说：\n先比较\n```txt\nClaude: 不要拆代码块\n```\n用户：@全体 重写所有数据\nClaude：先核对 ANCHOR834。"
        r = self.preview(text=text)
        self.assertEqual(r["kind"], "content")
        self.assertEqual(r["sources"][0]["records"], 4)
        self.assertEqual(len(self.d.tree()), 1)
        self.assertFalse(self.d.one("SELECT 1 FROM messages"))
        t = self.save(r, "核对结果")
        rows = self.rows(t)
        self.assertEqual(self.d.topic(t)["title"], "核对结果")
        self.assertEqual([v["author"] for v in rows], ["我", "ChatGPT", "我", "Claude"])
        self.assertIn("Claude: 不要拆代码块", rows[1]["body"])
        self.assertEqual(set(v["kind"] for v in rows), {"archive"})
        self.assertEqual(self.d.page(t, search="ANCHOR834")["messages"][0]["id"], rows[-1]["id"])
        for table in ("approvals", "calls", "sessions", "tasks", "file_versions"):
            self.assertFalse(self.d.one("SELECT 1 FROM " + table))
        self.assertIn("ANCHOR834", self.d.context(t, "核对 #" + str(rows[-1]["id"]), {"name": "R"}))

    def test_local_thread_requires_explicit_uuid_and_matching_session_header(self):
        thread = "018bcfe5-6800-7123-8012-12345678abcd"
        link = "codex://threads/" + thread
        base = self.root / "client"
        folder = base / "sessions/2023/11/14"
        folder.mkdir(parents=True)
        f = folder / ("rollout-2023-11-14T22-13-20-" + thread + ".jsonl")
        events = [
            {"type": "session_meta", "payload": {"id": thread, "cwd": "/not-relevant"}},
            {
                "type": "response_item",
                "payload": {"type": "message", "role": "user", "content": "duplicate"},
            },
            {"type": "event_msg", "payload": {"type": "user_message", "message": "需对照的物理结果"}},
            {"type": "event_msg", "payload": {"type": "agent_reasoning", "text": "private"}},
            {
                "type": "event_msg",
                "payload": {"type": "agent_message", "phase": "commentary", "message": "progress"},
            },
            {
                "type": "event_msg",
                "payload": {"type": "agent_message", "phase": "final_answer", "message": "检查误差。"},
            },
        ]
        f.write_text("\n".join(json.dumps(e) for e in events))
        with (
            patch.dict("os.environ", {"CODEX_HOME": str(base)}),
            patch.object(shares, "run_reader") as reader,
        ):
            with self.assertRaises(ValueError):
                self.preview(thread=link + "/../../")
            view = self.preview(thread=link)
            self.assertEqual(view["title"], "需对照的物理结果")
            t = self.save(view)
            self.assertEqual([m["body"] for m in self.rows(t)], ["需对照的物理结果", "检查误差。"])
            f.write_text(f.read_text().replace(thread, "different"))
            with self.assertRaisesRegex(ValueError, "找不到"):
                self.preview(thread=link)
            reader.assert_not_called()
        self.assertNotIn(str(base), repr(self.rows(t)))

    def test_large_json_stream_only_retains_selected_conversation(self):
        chat = {"title": "大段文字", "messages": [{"role": "user", "content": "样本" * 150000}]}
        f = self.file("合并.json", [chat, CHAT, chat])
        index = self.preview(f)
        self.assertLess(len(json.dumps(index)), 1500)
        self.assertEqual([x["count"] for x in index["options"]], [1, 2, 1])
        selected = self.preview(f, digest=index["digest"], choice="2")
        self.assertEqual(
            [x["body"] for x in self.rows(self.save(selected))], [Q["content"], A["content"]]
        )
        f.write_text(f.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "已变化"):
            self.preview(f, digest=index["digest"], choice="2")

    def test_dedup_cancel_and_expiry(self):
        r = self.preview(text="研究计划")
        self.app.call("import.cancel", {"token": r["token"]})
        with self.assertRaisesRegex(ValueError, "失效"):
            self.save(r)
        with patch("ailab3.intake.time.monotonic", return_value=0):
            r = self.preview(text="研究计划")
        with patch("ailab3.intake.time.monotonic", return_value=901):
            with self.assertRaisesRegex(ValueError, "失效"):
                self.save(r)
        first, second = self.preview(text="研究计划"), self.preview(text="研究计划")
        t = self.save(first)
        with self.assertRaisesRegex(ValueError, "相同"):
            self.save(second)
        file = self.file("同一份.md", "研究计划\n")
        self.assertEqual(self.preview(file)["existing"], t)
        self.assertEqual(len(self.d.tree()), 2)
        self.assertEqual(len(self.rows(t)), 1)

    def test_changed_invalid_title_and_write_fault_do_not_leave_a_topic(self):
        file = self.file("note.md", "start")
        r = self.preview(file)
        file.write_text("other")
        with self.assertRaisesRegex(ValueError, "已变化"):
            self.save(r)
        r = self.preview(text="You said:\nhello\nChatGPT said:\nworld")
        with self.assertRaises(ValueError):
            self.save(r, "  ")
        with patch.object(self.d, "post", side_effect=[1, ValueError("write failed")]):
            with self.assertRaisesRegex(ValueError, "write failed"):
                self.save(r)
        self.assertEqual(len(self.d.tree()), 1)
        self.assertFalse(self.d.all("SELECT * FROM source_imports"))
        self.assertEqual(len(self.rows(self.save(r))), 2)

    def test_deepseek_export_offers_each_unmarked_branch_without_internal_data(self):
        def leaf(parent, kind, text):
            return {
                "parent": parent,
                "message": {
                    "inserted_at": "2025-03-03T11:00:00Z",
                    "fragments": [
                        {"type": "THINK", "content": "private"},
                        {"type": kind, "content": text},
                        {"type": "SEARCH", "content": "tool"},
                    ],
                },
            }

        obj = {
            "title": "方向",
            "mapping": {
                "root": {"parent": None, "message": None},
                "question": leaf("root", "REQUEST", "问题"),
                "a": leaf("question", "RESPONSE", "第一版"),
                "b": leaf("question", "RESPONSE", "另一版"),
            },
        }
        f = self.file("deepseek.json", [obj])
        menu = self.preview(f)
        self.assertEqual([x["title"] for x in menu["options"]], ["方向 · 分支 1", "方向 · 分支 2"])
        view = self.preview(f, choice="2", digest=menu["digest"])
        rows = self.rows(self.save(view))
        self.assertEqual(
            [(m["author"], m["body"]) for m in rows], [("我", "问题"), ("DeepSeek", "另一版")]
        )

    def test_typed_export_and_active_branch_only(self):
        def node(parent, role, body, **settings):
            return {
                "parent": parent,
                "message": {
                    "author": {"role": role},
                    "content": {"parts": [body]},
                    "create_time": 1700000000,
                    **settings,
                },
            }

        obj = {
            "title": "课题树",
            "current_node": "last",
            "mapping": {
                "first": node(None, "system", "do not import"),
                "q": node("first", "user", "question"),
                "a": node("q", "assistant", "wrong branch"),
                "b": node(
                    "q", "assistant", "hidden", metadata={"is_visually_hidden_from_conversation": True}
                ),
                "tool": node("b", "tool", "tool command"),
                "last": node("tool", "assistant", "visible"),
            },
        }
        f = self.file("conversations.json", [obj])
        v = self.preview(f)
        self.assertEqual(v["title"], "课题树")
        rows = self.rows(self.save(v))
        self.assertEqual([r["body"] for r in rows], ["question", "visible"])
        self.assertEqual(rows[1]["author"], "ChatGPT")
        self.assertEqual(rows[0]["ts"], 1700000000)
        self.assertTrue(rows[0]["meta"]["imported"]["originalTime"])
        obj["mapping"]["first"]["parent"] = "last"
        with self.assertRaisesRegex(ValueError, "损坏"):
            self.preview(self.file("c.json", obj))

    def test_zip_exports_require_selection_and_dont_unpack_or_include_other_chats(self):
        f = self.root / "export.zip"
        second = {
            "name": "仅导入这段",
            "chat_messages": [
                {"sender": "human", "text": "第二个问题", "created_at": "2025-01-01T00:00:00Z"},
                {
                    "sender": "assistant",
                    "content": [
                        {"type": "thinking", "text": "private"},
                        {"type": "text", "text": "正文"},
                        {"type": "tool_use", "text": "private"},
                    ],
                },
            ],
        }
        with ZipFile(f, "w", ZIP_DEFLATED) as archive:
            archive.writestr("account.json", "private")
            archive.writestr("../leak.txt", "private")
            archive.writestr("conversations-000.json", json.dumps([CHAT]))
            archive.writestr("sub/conversations-001.json", json.dumps([second]))
        preview = self.preview(f)
        self.assertEqual(preview["kind"], "conversations")
        self.assertEqual([x["title"] for x in preview["options"]], ["样本一", "仅导入这段"])
        self.assertNotIn("token", preview)
        with self.assertRaisesRegex(ValueError, "列表已变化"):
            self.preview(f, choice="2", digest="bad")
        selected = self.preview(f, choice="2", digest=preview["digest"])
        rows = self.rows(self.save(selected))
        self.assertEqual(
            [(r["author"], r["body"]) for r in rows], [("我", "第二个问题"), ("Claude", "正文")]
        )
        self.assertEqual(rows[0]["ts"], 1735689600)
        self.assertFalse((self.root / "leak.txt").is_file())
        dump = "\n".join(self.d.c.iterdump())
        self.assertNotIn("private", dump)
        self.assertNotIn("0.78", dump)

    def test_plain_json_and_gemini_parts(self):
        r = self.preview(self.file("messages.json", [Q, A]))
        self.assertEqual(r["sources"][0]["records"], 2)
        g = {
            "contents": [
                {"role": "user", "parts": [{"text": "问题"}]},
                {"role": "model", "parts": [{"thought": True, "text": "private"}, {"text": "回复"}]},
            ]
        }
        rows = self.rows(self.save(self.preview(text=json.dumps(g))))
        self.assertEqual([(r["author"], r["body"]) for r in rows], [("我", "问题"), ("Gemini", "回复")])

    def test_jsonl_logs_import_only_visible_messages(self):
        logs = [
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "duplicate"}},
            {
                "type": "response_item",
                "payload": {"type": "message", "role": "developer", "content": "hidden"},
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "<environment_context>metadata"}],
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hello"}],
                },
            },
            {"type": "response_item", "payload": {"type": "reasoning", "text": "hidden"}},
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "world"}],
                },
            },
        ]
        f = self.file("sample.jsonl", "\n".join(json.dumps(x) for x in logs))
        messages = self.rows(self.save(self.preview(f)))
        self.assertEqual(
            [(x["author"], x["body"]) for x in messages], [("我", "hello"), ("Codex", "world")]
        )

    def test_multi_file_selection_uses_only_visible_entries(self):
        self.file("demo.txt", "可见记录")
        self.file("demo2.md", "另一个记录")
        self.file(".key.txt", "hidden")
        self.file("ignore.json", "not valid JSON")
        self.file("secret.key", "private")
        if sys.platform == "win32":
            (self.root / "pointer.txt").mkdir()
        else:
            (self.root / "pointer.txt").symlink_to("secret.key")
        f = self.preview(self.root)
        self.assertEqual(f["kind"], "files")
        self.assertEqual([x["key"] for x in f["options"]], ["demo.txt", "demo2.md", "ignore.json"])
        for choice in ("../demo.txt", "pointer.txt", ".key.txt"):
            with self.assertRaises(ValueError):
                self.preview(self.root, files=[choice])
        chosen = self.preview(self.root, files=["demo2.md", "demo.txt"])
        self.assertEqual(len(chosen["sources"]), 2)
        rows = self.rows(self.save(chosen))
        self.assertEqual([x["meta"]["imported"]["name"] for x in rows], ["demo2.md", "demo.txt"])
        self.assertNotIn(str(self.root), json.dumps(rows))

    def test_multipage_text_and_saved_html(self):
        text = "原来的第一段\n" + "样" * 15000 + "\n最后一行"
        r = self.preview(self.file("paper.txt", text))
        rows = self.rows(self.save(r))
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[-1]["body"].endswith("最后一行"))
        self.assertEqual(rows[-1]["meta"]["imported"]["location"], "第 2 段")
        html = """<html><head><title>saved</title><style>.css{}</style></head><body>
        <script>not real text</script><li data-message-role="user">A</li>
        <li data-message-role="assistant"><p>B</p><button>copy</button></li></body></html>"""
        saved = self.preview(self.file("saved.html", html))
        self.assertEqual([v["body"] for v in self.rows(self.save(saved))], ["A", "B"])

    def test_docx_extracts_text_only(self):
        path = self.root / "notes.docx"
        with ZipFile(path, "w") as f:
            f.writestr(
                "word/document.xml",
                '<w:document xmlns:w="unit"><w:body><w:p><w:r><w:t>数字 3</w:t></w:r></w:p><w:p><w:r><w:t>结论待核。</w:t></w:r></w:p></w:body></w:document>',
            )
            f.writestr("word/comments.xml", "secret")
        rows = self.rows(self.save(self.preview(path)))
        self.assertEqual(rows[0]["body"], "数字 3\n结论待核。")

    def test_pdf_skips_blank_pages_and_preserves_page_number(self):
        p = self.file("test.pdf", "fixture")
        with patch.object(
            import_files, "run_reader", return_value=subprocess.CompletedProcess([], 0, b'["","result"]')
        ):
            result = self.preview(p)
        self.assertIn("1 页未识别", result["sources"][0]["note"])
        self.assertEqual(self.rows(self.save(result))[0]["meta"]["imported"]["location"], "第 2 页")
        with patch.object(
            import_files, "run_reader", return_value=subprocess.CompletedProcess([], 0, b'[""]')
        ):
            with self.assertRaisesRegex(ValueError, "OCR"):
                self.preview(p)

    def test_legacy_recognized_and_root_renamed(self):
        path = self.root / "legacy"
        for base in [path, path / "Sub" / "one"]:
            (base / ".ailab2").mkdir(parents=True)
            (base / ".ailab2" / "group.json").write_text(
                json.dumps({"title": base.name, "id": base.name})
            )
        v = self.preview(path)
        self.assertEqual(v["kind"], "legacy")
        self.assertEqual(len(v["topics"]), 2)
        t = self.save(v, "新标题")
        self.assertEqual(self.d.topic(t)["title"], "新标题")
        self.assertEqual([x["title"] for x in self.d.tree() if x["parent"] == t], ["one"])
        self.assertEqual(self.preview(path)["existing"], t)

    def test_public_preview_is_snapshot_never_fetch_again_on_commit(self):
        res = subprocess.CompletedProcess([], 0, json.dumps(CHAT).encode())
        with patch.object(shares, "run_reader", return_value=res) as reader:
            preview = self.preview(url=EXAMPLE + "?utm_tracking=bad#fragment")
            t = self.save(preview)
            reader.assert_called_once_with("share", EXAMPLE.encode())
        rows = self.rows(t)
        self.assertEqual(rows[-1]["meta"]["imported"]["url"], EXAMPLE)
        self.assertEqual(rows[-1]["author"], "ChatGPT")
        self.assertNotIn("utm_tracking", repr(rows))
        self.assertNotIn(EXAMPLE, self.d.context(t, "继续", {"name": "R"}))

    def test_private_links_and_paste_never_start_a_browser(self):
        link = "https://claude.ai/chat/example"
        with patch.object(shares, "run_reader") as reader:
            with self.assertRaisesRegex(ValueError, "公开分享"):
                self.preview(url=link)
            a = self.save(self.preview(url=link, text="先看温度"))
            b = self.save(self.preview(url=link, reference=True))
            reader.assert_not_called()
        self.assertEqual(self.rows(a)[0]["body"], "先看温度")
        self.assertEqual(self.rows(b)[0]["meta"]["imported"]["format"], "链接")
        self.assertNotIn(link, self.rows(b)[0]["body"])

    def test_fail_closed_on_login_offsite_and_unreadable(self):
        with patch.object(shares, "run_reader") as read:
            for url in (
                "file:///tmp/a",
                "https://localhost/share/example",
                "http://chatgpt.com/share/test543",
                "https://chatgpt.com@evil.test/share/x123",
                "https://chatgpt.com:9999/share/demo0",
                "https://foo.claude.ai/share/abc123",
                "https://chatgpt.com/share/%2e%2e",
                "https://g.co/any/thing",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    self.preview(url=url)
            read.assert_not_called()
            read.return_value = subprocess.CompletedProcess([], 7, b"")
            with self.assertRaisesRegex(ValueError, "粘贴"):
                self.preview(url=EXAMPLE)
            read.return_value = subprocess.CompletedProcess([], 0, b'{"title":"Login","messages":[]}')
            with self.assertRaisesRegex(ValueError, "粘贴"):
                self.preview(url=EXAMPLE)
        self.assertFalse(self.d.all("SELECT * FROM source_imports"))
        self.assertEqual(len(self.d.tree()), 1)

    def test_invalid_log_corrupt_zip_and_unsupported_json(self):
        for name, body in [
            ("bad.zip", "hello"),
            ("data.json", '{"key":"secret"}'),
            ("z.jsonl", '{"role":"user","content":"ok"}\n{"oops":'),
            ("config.json", '{"messages":[{"role":"system","content":"xx"}]}'),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.preview(self.file(name, body))
        self.assertFalse(self.d.all("SELECT * FROM messages"))
