import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from ailab3 import providers, quota, work
from ailab3.chat import per_turn


class Clients(unittest.TestCase):
    def test_metering_cache_and_optional_fields(self):
        self.assertEqual(providers.counts(None), {})
        self.assertEqual(
            providers.counts(
                {
                    "input_tokens": 3,
                    "cache_read_input_tokens": 17,
                    "cache_creation_input_tokens": 4,
                    "output_tokens": 1,
                }
            ),
            {"input": 24, "cached": 17, "output": 1},
        )
        self.assertEqual(
            providers.counts({"prompt_tokens": 10, "prompt_cache_hit_tokens": 8}),
            {"input": 10, "cached": 8},
        )
        self.assertEqual(
            providers.counts({"input_token_count": 50, "cache_read_tokens": 30}),
            {"input": 80, "cached": 30},
        )
        last = {
            "usage": json.dumps({"input_tokens": 9011, "cached_input_tokens": 7040, "output_tokens": 7})
        }
        raw = {"input_tokens": 18047, "cached_input_tokens": 16048, "output_tokens": 14}
        self.assertEqual(per_turn("gpt", raw, last), {"input": 9036, "output": 7, "cached": 9008})
        self.assertEqual(per_turn("claude", raw, last), providers.counts(raw))

    def test_missing_account_and_session_are_distinct(self):
        for yes in [
            "error_during_execution: No conversation found with session ID: 123456",
            "Error: thread/resume failed: no rollout found for thread id 123 (code -32600)",
            'conversation "abc-123" not found',
            json.dumps({"message": 'conversation "abc-123" not found'}),
        ]:
            self.assertTrue(providers.session_lost(yes))
        for no in [
            "conversation failed: model not found",
            "session server not found",
            "no saved session permission",
            "account not found",
            "quota exceeded",
            "thread timeout",
        ]:
            self.assertFalse(providers.session_lost(no))

    def test_real_stdio_shape_and_stderr(self):
        with tempfile.TemporaryDirectory() as folder:
            m = dict(provider="claude", model="haiku", effort="low")
            code = 'import json,sys\nsys.stdin.read()\nprint(json.dumps({"type":"result","subtype":"error_during_execution","is_error":True}))\nprint("No conversation found with session ID: abc-123",file=sys.stderr)\nsys.exit(1)'
            with patch.object(
                providers, "command", return_value=([sys.executable, "-c", code], "short")
            ):
                with self.assertRaisesRegex(RuntimeError, "session not found"):
                    providers.invoke(m, "ask", folder, threading.Event(), session="abc-123")

    def test_stream_boundaries(self):
        parts = []
        a = providers.Stream("claude", parts.append)
        a.ingest({"type": "system", "subtype": "init", "session_id": "s-12345", "model": "model"})
        a.ingest(
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "thinking", "thinking": "hidden"},
                        {"type": "text", "text": "ok"},
                    ]
                },
            }
        )
        a.ingest({"type": "result", "subtype": "success", "result": "ok", "usage": {"input_tokens": 8}})
        self.assertEqual((a.session, a.complete, a.text, a.usage), ("s-12345", True, "ok", {"input": 8}))
        self.assertEqual(parts, ["ok"])
        c = providers.Stream("gpt", parts.append)
        c.ingest({"type": "thread.started", "thread_id": "thread-1"})
        c.ingest({"type": "item.completed", "item": {"type": "agent_message", "text": "test"}})
        c.ingest({"type": "turn.completed", "usage": {"input_tokens": 88, "cached_input_tokens": 64}})
        self.assertEqual((c.session, c.complete, c.text), ("thread-1", True, "test"))
        c.ingest({"type": "item.started", "item": {"type": "command_execution"}})
        self.assertTrue(c.blocked)
        g = providers.Stream("gemini", parts.append)
        g.ingest({"type": "init", "conversation_id": "sess-123", "init": {"model": "gemini-example"}})
        g.ingest(
            {"type": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "a"}}
        )
        g.ingest({"type": "result", "result": {"status": "SUCCESS", "response": "abc"}})
        self.assertEqual((g.session, g.model, g.text), ("sess-123", "gemini-example", "abc"))
        g.ingest({"type": "step_update", "step_update": {"step_type": "tool"}})
        self.assertTrue(g.blocked)

    def test_commands_enforce_boundaries(self):
        with patch.object(providers, "executable", return_value="/example/client"):
            for sid in (None, "abcde-1"):
                cmd, data = providers.command("gpt", "test-1", "low", "body", sid)
                self.assertIn("read-only", cmd)
                self.assertIn("never", cmd)
                self.assertIn("--ignore-user-config", cmd)
                self.assertIn("shell_tool", cmd)
                self.assertEqual(data, "body")
                self.assertEqual("resume" in cmd, bool(sid))
                cmd, data = providers.command("claude", "haiku", "low", "body", sid)
                self.assertEqual(cmd[cmd.index("--tools") + 1], "")
                self.assertNotIn("--restricted", cmd)
                self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "")
                self.assertTrue(json.loads(cmd[cmd.index("--settings") + 1])["disableAllHooks"])
                self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")
                self.assertEqual(cmd[cmd.index("--permission-prompts") + 1], "none")
                self.assertIn("--disable-slash-commands", cmd)
                self.assertIn("--strict-mcp-config", cmd)
                self.assertEqual(json.loads(cmd[cmd.index("--mcp-config") + 1]), {"mcpServers": {}})
                cmd, data = providers.command("gemini", "gemini-test", "", "body", sid)
                self.assertIn("--disable-slash-commands", cmd)
                self.assertFalse(json.loads(cmd[cmd.index("--settings") + 1])["useG1Credits"])
        with self.assertRaises(ValueError):
            providers.validate("gemini", "unexpected", "low")

    def test_redaction(self):
        v = providers.redact("foo@example.org " + "sk-" + "x" * 18 + " bearer abcdefgh")
        for k in ("example.org", "xxxxxxxx", "abcdefgh"):
            self.assertNotIn(k, v)

    def test_optional_deepseek_stream_without_network(self):
        import io, urllib.request

        class Fake:
            def __init__(self, rows):
                self.rows = rows

            def open(self, request, timeout):
                assert request.full_url == "https://api.deepseek.com/chat/completions"
                return io.BytesIO(self.rows)

        data = b'data: {"choices":[{"delta":{"content":"ok"}}]}\n'
        with patch.dict("os.environ", DEEPSEEK_API_KEY="fixture"):
            with patch.object(urllib.request, "build_opener", return_value=Fake(data)):
                with self.assertRaises(RuntimeError):
                    providers.deepseek("deepseek-flash", "hello", threading.Event(), lambda _: None)
            with patch.object(
                urllib.request, "build_opener", return_value=Fake(data + b"data: [DONE]\n")
            ):
                self.assertEqual(
                    providers.deepseek("deepseek-flash", "hi", threading.Event(), lambda _: None).text,
                    "ok",
                )

    def test_stale_or_partial_quota(self):
        now = time.time()
        rows = [
            {"provider": "codex", "error": "test"},
            {
                "provider": "claude",
                "usage": {
                    "primary": {"usedPercent": 95, "resetsAt": "2001-03-04T00:00:00Z"},
                    "secondary": {"usedPercent": 13, "resetsAt": "2099-03-04T00:00:00Z"},
                },
            },
        ]
        out = quota.parse(rows, now)
        self.assertEqual(list(out), ["claude"])
        self.assertEqual([x["pct"] for x in out["claude"]], [13])

    def test_stream_hides_action_text_even_when_fences_arrive_in_pieces(self):
        prefix = "已核对\n~~~python\nprint(1)\n~~~\n"
        for fence in ("~~~", chr(96) * 3):
            body = prefix + fence + 'ailab\n[{"op":"memo","text":"私有文字"}]\n' + fence
            for step in range(1, len(body) + 1):
                parts = []
                show = work.preview_text(parts.append)
                for i in range(0, len(body), step):
                    show(body[i : i + step])
                self.assertEqual("".join(parts), prefix)
            reply, edits = work.extract(body)
            self.assertEqual(reply, prefix.strip())
            self.assertEqual(edits[0]["text"], "私有文字")

    def test_only_final_explicit_action_fences(self):
        body = 'hello\n~~~ailab\n{"op":"task","title":"check"}\n~~~'
        for raw in (body, body.replace("~~~", chr(96) * 3)):
            text, items = work.extract(raw)
            self.assertEqual((text, items[0]["title"]), ("hello", "check"))
        self.assertFalse(work.extract(body + "\nquoted example")[1])
        self.assertFalse(work.extract("ordinary JSON\n{}")[1])
        self.assertEqual(work.extract("~~~ailab\n[]\n~~~"), ("[skip]", []))
        self.assertEqual(work.extract("OK\n~~~ailab\n[ ]\n~~~"), ("OK", []))
        with self.assertRaises(ValueError):
            work.extract("OK\n~~~ailab\n[12]\n~~~")
