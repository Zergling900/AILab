"""Model discovery and per-call subscription clients. Never persist raw CLI events."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import tomllib
from pathlib import Path
from . import client_packages, host

DEFAULTS = {
    "gpt": ("GPT", "gpt-6.1-terra", "low"),
    "claude": ("Claude", "haiku", "low"),
    "gemini": ("Gemini", "gemini-4-neon-low", ""),
    "deepseek": ("DeepSeek", "deepseek-flash", ""),
}
HOME = Path.home()
DS_KEY = HOME / ".config/ailab/deepseek.key"
EFFORTS = ("", "low", "medium", "high", "xhigh", "max")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,99}")


def windows_cli(name, override):
    # Never pass a prompt (especially agy's -p value) through a shell launcher.
    # Resolve known npm shims to the installed JS entry point instead of parsing .cmd.
    roots = [HOME / ".local/bin", HOME / ".antigravity/bin", HOME / ".codex/bin"]
    for variable, suffix in (
        ("APPDATA", "npm"), ("LOCALAPPDATA", "Microsoft/WinGet/Links"), ("LOCALAPPDATA", "agy/bin")
    ):
        if os.getenv(variable):
            roots.append(Path(os.environ[variable]) / suffix)
    candidates = ([override] if override else [
        shutil.which(name + ".exe"), shutil.which(name + ".cmd"),
        *[d / (name + ext) for d in roots for ext in (".exe", ".cmd")],
    ])
    entries = {
        "codex": "@openai/codex/bin/codex.js",
        "claude": "@anthropic-ai/claude-code/cli.js",
    }
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.is_absolute() or not path.is_file():
            continue
        if path.suffix.lower() == ".exe":
            return str(path)
        if path.suffix.lower() == ".cmd" and name in entries:
            module = path.parent / "node_modules" / entries[name]
            if module.is_file() and shutil.which("node.exe"):
                return str(module)
    return ""


def executable(key):
    if key == "deepseek":
        return ""
    name = {"gpt": "codex", "claude": "claude", "gemini": "agy"}[key]
    if host.WINDOWS:
        override = os.getenv("AILAB3_" + name.upper())
        native = windows_cli(name, override)
        return native if native or override else client_packages.installed(key)
    options = [os.getenv("AILAB3_" + name.upper()), shutil.which(name)]
    if key == "gpt":
        rel = "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
        options += [
            "/Applications/" + rel,
            HOME / "Applications" / rel,
            "/Applications/Codex.app/Contents/Resources/codex",
            HOME / ".codex/bin/codex",
        ]
    if key == "claude":
        versions = (HOME / "Library/Application Support/Claude/claude-code").glob(
            "*/*/claude.app/Contents/MacOS/claude"
        )
        options += sorted(
            versions, key=lambda p: tuple(map(int, re.findall(r"\d+", p.parents[4].name))), reverse=True
        )
    if key == "gemini":
        options += [
            HOME / ".antigravity/bin/agy",
            "/Applications/Antigravity.app/Contents/Resources/bin/agy",
            HOME / "Library/Application Support/Antigravity/bin/agy",
            HOME / "Desktop/AILab/.local/antigravity/agy",
            HOME / "Desktop/AILab3/.local/antigravity/agy",
        ]
    options += [Path(p) / name for p in (HOME / ".local/bin", "/opt/homebrew/bin", "/usr/local/bin")]
    native = next(
        (
            str(p)
            for p in options
            if p and Path(p).is_absolute() and Path(p).is_file() and os.access(p, os.X_OK)
        ),
        "",
    )
    return native or client_packages.installed(key)


def providers(*, detect=True):
    result = {}
    for key, (name, model, effort) in DEFAULTS.items():
        models = [model]
        if key == "gpt" and detect:
            try:
                entries = json.loads((HOME / ".codex/models_cache.json").read_text())["models"]
                models.extend(
                    x["slug"]
                    for x in entries
                    if x.get("visibility") == "list" and x.get("slug", "").startswith("gpt-")
                )
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
        elif key == "claude":
            models += ["sonnet", "opus"]
        elif key == "gemini":
            models += [
                "gemini-4-neon-medium",
                "gemini-4-neon-high",
                "gemini-4-carbon-low",
                "gemini-4-carbon-medium",
                "gemini-4-carbon-high",
            ]
        ok = detect and (
            bool(os.getenv("DEEPSEEK_API_KEY") or (not host.WINDOWS and DS_KEY.is_file()))
            if key == "deepseek"
            else bool(executable(key))
        )
        result[key] = dict(
            name=name,
            available=ok,
            model=model,
            effort=effort,
            models=list(dict.fromkeys(models)),
            api=key == "deepseek",
        )
    return result


def validate(provider, model, effort):
    if provider not in DEFAULTS or not isinstance(model, str) or not MODEL_ID.fullmatch(model):
        raise ValueError("未知通道或型号，请检查成员设置。")
    if effort not in EFFORTS or (provider in ("gemini", "deepseek") and effort):
        raise ValueError("该通道不支持此档位，请在型号中选择。")
    if provider == "gemini" and not model.startswith("gemini-"):
        raise ValueError("Antigravity 通道只使用 Gemini 型号。")


def redact(s):
    text = re.sub(r"(?i)(?:sk-|bearer\s+|gh[pousr]_)[\w.+-]{8,}", "[已隐藏]", str(s))
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.\w+\b", "[账号]", text)
    return text.replace(str(HOME), "~")[:450]


def session_lost(message):
    """Only a confirmed missing conversation merits a second invocation."""
    text = str(message)
    try:
        record = json.loads(text)
        if isinstance(record, dict) and isinstance(record.get("message"), str):
            text = record["message"]
    except ValueError:
        pass
    text = text.replace('\\"', '"')
    return (
        re.search(
            r"no conversation found with session id\b|no rollout found for thread(?: id)?\b|"
            r'\bconversation\s+["\x27][\w-]+["\x27]\s+not found\b|'
            r"\b(?:conversation|session|thread) (?:not found|does not exist)\b|"
            r"\bno (?:saved )?session found with id\b",
            text,
            re.I,
        )
        is not None
    )


def codex_memory(session):
    """Respect local memory consent without loading plugins, hooks or arbitrary CLI options."""
    home = Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
    try:
        with (home / "config.toml").open("rb") as f:
            cfg = tomllib.load(f)
        if cfg.get("features", {}).get("memories") is not True:
            return []
        options = cfg.get("memories", {})
        if not isinstance(options, dict):
            return []
    except (OSError, ValueError, AttributeError):
        return []
    flags = ["--enable", "memories"]
    for key in ("use_memories", "generate_memories", "disable_on_external_context"):
        if type(options.get(key)) is bool:
            flags += ["-c", f"memories.{key}={str(options[key]).lower()}"]
    # exec resume has no --read-memories switch. Its original prompt is already saved.
    if not session and options.get("use_memories", True):
        flags.append("--read-memories")
    return flags


def claude_settings():
    # --restricted suppresses project auto memory in current Claude Code. Start
    # with empty setting sources and allow only this one local preference.
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
    options = {"disableAllHooks": True, "autoMemoryEnabled": True}
    try:
        data = json.loads((home / "settings.json").read_text(encoding="utf-8"))
        if isinstance(data, dict) and type(data.get("autoMemoryEnabled")) is bool:
            options["autoMemoryEnabled"] = data["autoMemoryEnabled"]
    except (OSError, ValueError):
        pass
    return json.dumps(options)


def command(provider, model, effort, prompt, session=None, retain=False):
    validate(provider, model, effort)
    exe = executable(provider)
    if not exe:
        raise RuntimeError("未找到 " + DEFAULTS[provider][0] + " 客户端。请先安装并登录官方 CLI。")
    if provider == "gpt":
        args = [
            exe,
            "-a",
            "never",
            "exec",
            "--skip-git-repo-check",
            "--json",
            "--ephemeral",
            "--ignore-user-config",
            "--sandbox",
            "read-only",
            "--web-search",
            "disabled",
            "--no-subagents",
            "-m",
            model,
        ]
        for flag in ("shell_tool", "unified_exec", "plugins", "apps"):
            args += ["--disable", flag]
        args += ["-c", "project_doc_max_bytes=0", "-c", "mcp_servers={}"]
        args += codex_memory(session)
        if effort:
            args += ["-c", f'model_reasoning_effort="{effort}"']
        if retain or session:
            args.remove("--ephemeral")
        if session:
            args.remove("--no-subagents")
            args.remove("--sandbox")
            args.remove("read-only")
            i = args.index("exec")
            args[i : i + 1] = ["-s", "read-only", "exec", "resume"]
            args.append(session)
        return args + ["-"], prompt
    if provider == "claude":
        args = [
            exe,
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--setting-sources",
            "",
            "--settings",
            claude_settings(),
            "--no-chrome",
            "--disable-slash-commands",
            "--permission-prompts",
            "none",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--permission-mode",
            "dontAsk",
            "--tools",
            "",
            "--model",
            model,
            "--max-turns",
            "2",
        ]
        if effort:
            args += ["--effort", effort]
        if retain or session:
            args.remove("--no-session-persistence")
        if session:
            args.extend(["--resume", session])
        return args, prompt
    options = {
        "toolPermission": "request-review",
        "allowNonWorkspaceAccess": False,
        "useG1Credits": False,
        "statusLine": {"enabled": False},
        "title": {"enabled": False},
        "modelProvider": "",
        "permissions": {
            "allow": [],
            "ask": [],
            "deny": [
                s + "(*)"
                for s in ["mcp", "execute_url", "command", "read_file", "write_file", "read_url"]
            ],
        },
    }
    return [
        exe,
        "--no-server",
        "--mode",
        "plan",
        "--settings",
        json.dumps(options),
        "--disable-slash-commands",
        "--output-format",
        "stream-json",
        "--model",
        model,
        "--print-timeout",
        "240s",
    ] + (["--conversation", session] if session else []) + ["-p", prompt], None


def counts(usage):
    """Normalize total input including cache. Missing counts stay unknown."""
    if not isinstance(usage, dict):
        return {}

    def number(*keys):
        for k in keys:
            val = usage.get(k)
            if isinstance(val, (int, float)) and val >= 0:
                return int(val)

    inp = number(
        "input_tokens", "prompt_tokens", "inputTokens", "promptTokenCount", "input_token_count", "prompt"
    )
    out = number(
        "output_tokens",
        "completion_tokens",
        "outputTokens",
        "candidatesTokenCount",
        "output_token_count",
        "completion",
    )
    read = number(
        "cached_input_tokens",
        "cache_read_input_tokens",
        "prompt_cache_hit_tokens",
        "cachedContentTokenCount",
        "cacheReadInputTokens",
        "cache_read_tokens",
    )
    if inp is not None and (
        "cache_read_input_tokens" in usage or "cache_creation_input_tokens" in usage
    ):
        inp += (read or 0) + (number("cache_creation_input_tokens") or 0)
    if inp is not None and "cache_read_tokens" in usage:
        inp += read or 0
    return {k: v for k, v in {"input": inp, "output": out, "cached": read}.items() if v is not None}


class Stream:
    def __init__(self, name, progress):
        self.name, self.progress = name, progress
        self.text = self.error = self.model = ""
        self.complete = False
        self.usage = {}
        self.usage_keys = []
        self.session = None
        self.raw = {}
        self.blocked = False
        self.tool_name = ""

    def add(self, s):
        if isinstance(s, str) and s:
            if len(self.text) + len(s) > 160000:
                raise ValueError("单次回复过长，请拆分任务。")
            self.text += s
            self.progress(s)

    def ingest(self, d):
        t = d.get("type") or d.get("event")
        if t in ("thread.started", "session.created", "system", "init") and not self.session:
            self.session = d.get("thread_id") or d.get("session_id") or d.get("conversation_id")
        if t in ("error", "turn.failed"):
            self.error = redact(d.get("message") or d.get("error") or "请求失败")
        if self.name == "gpt":
            item = d.get("item") or {}
            if item.get("type") in (
                "command_execution",
                "file_change",
                "mcp_tool_call",
                "web_search",
                "collab_agent_tool_call",
            ):
                self.blocked = True
            if t == "item.completed" and item.get("type") in ("agent_message", "assistant_message"):
                self.add(("\n" if self.text else "") + (item.get("text") or ""))
            if t == "turn.completed":
                self.complete = True
                self.error = ""
                self.measure(d.get("usage"))
        elif self.name == "claude":
            if t == "system" and d.get("subtype") == "init":
                self.model = d.get("model", "")
            if t == "assistant":
                for part in d.get("message", {}).get("content", []):
                    if part.get("type") == "text":
                        self.add(part.get("text"))
                    if part.get("type") == "tool_use":
                        self.blocked = True
            if t == "result":
                self.measure(d.get("usage"))
                if d.get("is_error") or d.get("subtype") != "success":
                    self.error = redact(d.get("result") or d.get("errors") or d.get("subtype"))
                else:
                    self.complete = True
                    if not self.text:
                        self.add(d.get("result"))
        else:
            if t == "init":
                self.model = d.get("init", {}).get("model", "")
            if t == "step_update":
                step = d.get("step_update", {})
                if step.get("step_type") == "agent_response":
                    self.add(step.get("text_delta"))
                if step.get("step_type") == "tool":
                    self.tool_name = str(
                        step.get("tool_name") or (step.get("tool_info") or {}).get("name") or "tool"
                    )[:60]
                    self.blocked = True
            if t == "result":
                result = d.get("result", {})
                self.measure(result.get("usage"))
                if result.get("status") != "SUCCESS":
                    self.error = redact(result.get("error") or result.get("status"))
                else:
                    self.complete = True
                    if result.get("response"):
                        if not isinstance(result["response"], str) or len(result["response"]) > 160000:
                            raise ValueError("客户端返回异常，请拆分任务。")
                        self.text = result["response"]

    def measure(self, d):
        self.usage = counts(d)
        self.usage_keys = list(d or {})
        self.raw = {k: v for k, v in (d or {}).items() if type(v) in (int, float)}


def stop_process(p):
    if p.poll() is None:
        if host.WINDOWS:
            try:
                host.stop_windows_tree(p.pid)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if p.poll() is None:
                p.kill()
            return
        try:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=1)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def native_command(cmd):
    if host.WINDOWS:
        if cmd[0].lower().endswith(".js"):
            node = shutil.which("node.exe")
            if not node:
                raise RuntimeError("此客户端需要 Node.js，请安装后重新打开工作台。")
            cmd.insert(0, node)
        if len(subprocess.list2cmdline(cmd).encode("utf-16-le")) >= 65534:
            raise ValueError("本轮内容超过 Windows 客户端命令行长度，请减少附件或缩短历史。")
    return cmd


def client_environment():
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        not in {
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_BASE_URL",
            "OPENAI_API_KEY",
            "OPENAI_BASE_URL",
            "DEEPSEEK_API_KEY",
            "GOOGLE_API_KEY",
            "GEMINI_API_KEY",
            "CLAUDECODE",
            "CLAUDE_CODE_ENTRYPOINT",
            "PYTHONHOME",
            "PYTHONPATH",
            "GOOGLE_APPLICATION_CREDENTIALS",
            "CODEX_THREAD_ID",
            "CODEX_SANDBOX",
        }
    }
    env.update(
        {
            "NO_COLOR": "1",
            "PYINSTALLER_RESET_ENVIRONMENT": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
    )
    return env


def invoke(
    member, prompt, room, cancel, progress=lambda _: None, timeout=260, session=None, retain=False
):
    provider, model, effort = member["provider"], member["model"], member["effort"]
    validate(provider, model, effort)
    if cancel.is_set():
        raise InterruptedError("已停止")
    if provider == "deepseek":
        return deepseek(model, prompt, cancel, progress)
    cmd, stdin = command(provider, model, effort, prompt, session, retain)
    cmd = native_command(cmd)
    env = client_environment()
    p = subprocess.Popen(
        cmd,
        cwd=room,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=not host.WINDOWS,
        creationflags=host.NO_WINDOW,
    )
    stream = Stream(provider, progress)
    errors = bytearray()

    def communicate():
        try:
            if stdin:
                p.stdin.write(stdin.encode())
            p.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        for line in iter(lambda: p.stderr.readline(4096), b""):
            errors.extend(line)
            if len(errors) > 4096:
                del errors[:-4096]

    finished = threading.Event()
    timed = threading.Event()

    def watch():
        cutoff = time.monotonic() + timeout
        while not finished.wait(0.12):
            if cancel.is_set() or time.monotonic() > cutoff:
                timed.set()
                stop_process(p)
                return

    writer = threading.Thread(target=communicate, daemon=True)
    writer.start()
    threading.Thread(target=watch, daemon=True).start()
    try:
        for raw in iter(lambda: p.stdout.readline(4_000_001), b""):
            if len(raw) > 4_000_000:
                raise ValueError("CLI 单条事件过大")
            try:
                event = json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            if isinstance(event, dict):
                stream.ingest(event)
            if stream.blocked:
                raise ValueError(
                    "该轮尝试在客户端执行外部工具，已中止。请通过工作台动作完成。" + stream.tool_name
                )
        code = p.wait()
        writer.join(timeout=1)
    finally:
        finished.set()
        stop_process(p)
        p.stdout.close()
        p.stderr.close()
        if not p.stdin.closed:
            p.stdin.close()
    if cancel.is_set():
        raise InterruptedError("已停止")
    if timed.is_set():
        raise TimeoutError("模型响应超时，本轮没有自动重试。")
    if stream.error or code or not stream.complete or not stream.text.strip():
        stderr = errors.decode(errors="replace").strip()
        if session and session_lost(stderr):
            # Some Claude builds report only error_during_execution in stdout.
            raise RuntimeError("session not found")
        raise RuntimeError(stream.error or redact(stderr[-440:]) or f"客户端未完成回复 (exit {code})")
    if provider == "gemini" and stream.model and model != stream.model:
        raise RuntimeError("客户端实际型号与设置不符：" + stream.model)
    return stream


def deepseek(model, prompt, cancel, progress):
    """Optional paid channel. One fixed HTTPS origin, no fallback or automatic retries."""
    import urllib.request, urllib.error
    import stat

    key = os.environ.get("DEEPSEEK_API_KEY")
    if host.WINDOWS and not key:
        raise RuntimeError("请在 Windows 用户环境变量中设置 DEEPSEEK_API_KEY，退出并重新打开工作台。")
    if not key:
        if (
            not DS_KEY.is_file()
            or DS_KEY.is_symlink()
            or DS_KEY.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)
        ):
            raise RuntimeError("请配置 DEEPSEEK_API_KEY 或受限权限的 ~/.config/ailab/deepseek.key")
        key = DS_KEY.read_text().strip()
    if not key:
        raise RuntimeError("DeepSeek 密钥为空")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_):
            return None

    body = {
        "model": model,
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 8192,
    }
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    stream = Stream("deepseek", progress)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as response:
            for line in response:
                if cancel.is_set():
                    raise InterruptedError("已停止")
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    stream.complete = True
                    break
                chunk = json.loads(data)
                stream.model = chunk.get("model") or stream.model
                if chunk.get("usage"):
                    stream.measure(chunk["usage"])
                for choice in chunk.get("choices", []):
                    stream.add(choice.get("delta", {}).get("content"))
                    if choice.get("finish_reason") not in (None, "stop"):
                        raise RuntimeError("DeepSeek 回复被截断，本轮不生效。")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"DeepSeek HTTP {e.code}，本轮不自动重试。") from None
    if not stream.complete or not stream.text.strip():
        raise RuntimeError("DeepSeek 未完整返回，本轮不生效。")
    return stream
