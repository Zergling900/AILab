"""The UI command surface. Model replies go through work.prepare, never this dispatcher."""

from __future__ import annotations
import os
import subprocess
from urllib.parse import urlsplit
import sys
import threading
from . import intake, knowledge, legacy, memory, plugins, providers, scope, themes, work
from .store import Store
if os.name == "nt":
    from .win_terminal import Terms
else:
    from .terminal import Terms
from .chat import Chat
from .client_setup import ClientSetup
from .quota import Quota


class App:
    def __init__(self, home, publish=lambda *_: None, invoke=providers.invoke):
        self.db = Store(home)
        self.publish = publish
        self.quota = Quota()
        self.chat = Chat(self.db, self.quota, self.publish, invoke)
        self.terms = Terms(publish)
        self.clients = ClientSetup(self.db, self.publish)
        self.legacy_lock = threading.Lock()
        self.intake = intake.Intake(self.db)

    def close(self):
        self.clients.close()
        self.terms.close()
        self.chat.close()
        self.db.close()

    def call(self, method, data=None):
        p = data or {}
        d = self.db
        t = p.get("topic")
        if method == "bootstrap":
            return dict(
                topics=d.tree(),
                settings=d.settings(),
                clientMode=self.clients.mode,
                providers=self.clients.profiles,
                busy=self.chat.status(),
                usage=d.usage(),
                quota=self.quota.snapshot(),
                plugins=plugins.discover(d.base),
                trajectory=scope.companion(),
                dataDir=str(d.base),
            )
        if method == "refresh":
            return self.clients.refresh()
        if method.startswith("setup."):
            return self.clients.call(method, p)
        if method == "memory.profile":
            return memory.profile(d)
        if method == "memory.profile.save":
            with self.chat.lock:
                if self.chat.active:
                    raise ValueError("请等待当前讨论结束后再修改个人说明。")
                return memory.set_profile(d, p["body"], p["version"])
        if method == "settings":
            d.set_pref(p["key"], p["value"])
            return d.settings()
        if method == "quota":
            return self.quota.refresh()
        if method == "create":
            return d.new(p["title"], p.get("parent"), p.get("focus", ""))
        if method == "import.preview":
            return self.intake.preview(p)
        if method == "import.commit":
            return self.intake.commit(p["token"], p["title"])
        if method == "import.cancel":
            return self.intake.discard(p["token"])
        if method == "legacy.preview":
            return legacy.scan(d, p["path"])
        if method == "legacy.import":
            with self.legacy_lock:
                return legacy.import_legacy(d, p["path"], p["fingerprint"])
        if method == "plugin.preview":
            return plugins.inspect_file(p["path"])
        if method == "theme.catalog":
            return themes.catalog(d)
        if method == "theme.preview":
            return themes.parse(themes.file_bytes(p["path"]) if "path" in p else p.get("text"))
        if method == "theme.save":
            return themes.save(d, p.get("draft"), p.get("revision"))
        if method == "theme.export":
            return themes.export(p.get("directory"), p.get("manifest"))
        if method == "plugin.install":
            return plugins.install(d.base, p["manifest"])
        if method == "web.open":
            url = p["url"]
            if (
                not isinstance(url, str)
                or len(url) > 4096
                or any(ord(ch) <= 32 or ch == "\\" for ch in url)
            ):
                raise ValueError("无效的网页地址。")
            info = urlsplit(url)
            if info.scheme not in ("https", "http") or not info.hostname or info.username is not None:
                raise ValueError("仅能打开 HTTP 或 HTTPS 网页。")
            return self.reveal(url)
        if method == "reveal.home":
            return self.reveal(d.base)
        if method == "status":
            return dict(busy=self.chat.status(), terminals=list(self.terms.sessions))
        if method == "usage":
            return d.all("""SELECT c.id,c.provider,c.model,c.effort,c.state,c.started,c.ended,c.chars,c.resumed,
                     c.inp,c.output,c.cached,m.name,t.title FROM calls c JOIN topics t ON t.id=c.topic
                     JOIN members m ON m.id=c.member ORDER BY c.started DESC LIMIT 80""")
        if method == "about":
            from . import __version__

            return dict(version=__version__, protocol=1)
        info = d.topic(t)
        if method == "topic":
            return d.summary(t, compact=p.get("compact") is True)
        if method == "progress":
            with d.lock:
                view = d.recent_exchange(t)
                view["records"] = [
                    card
                    for category in ("decision", "risk")
                    for card in knowledge.cards(d, t, limit=1, category=category)
                ]
                return view
        if method == "memory.status":
            return memory.status(d, t)
        if method == "memory.memo":
            return memory.memo(d, t, p["member"])
        if method == "questions":
            return d.questions(
                t, p.get("before"), p.get("after"), p.get("limit", 80), around=p.get("around")
            )
        if method == "messages":
            return d.page(
                t,
                p.get("before"),
                p.get("after"),
                p.get("limit"),
                p.get("search", ""),
                timeline=p.get("timeline") is True,
                around=p.get("around"),
            )
        if method == "full":
            return d.visible(t, p["id"])
        if method == "send":
            if self.clients.mode != "on" and p.get("note") is not True:
                raise ValueError("当前仅记笔记，请先在「连接 AI」中检测客户端。")
            return self.chat.send(
                t,
                p["body"],
                p.get("recipients"),
                p.get("rounds", 1),
                p.get("auto") is True,
                p.get("files"),
                p.get("note") is True,
                p.get("paid") is True,
                p.get("previewed") is True,
                lead=p.get("lead"),
            )
        if method == "stop":
            return self.chat.stop(t)
        if method == "action":
            return work.detail(d, t, p["key"])
        if method == "scope.list":
            return scope.catalogue(d.room(t))
        if method == "scope.load":
            return scope.view(
                d.room(t),
                p["file"],
                p.get("frame", 0),
                p.get("cutoff", 3.0),
                p.get("native") is True,
            )
        if method == "term.open":
            return self.terms.open(t, d.room(t), p["cols"], p["rows"])
        if method == "term.feed":
            return self.terms.feed(t, p.get("data"), p.get("cols"), p.get("rows"))
        if method == "term.close":
            return self.terms.stop(t)
        if method == "reveal":
            return self.reveal(d.room(t))
        if method == "files":
            return work.listing(d.room(t))
        if method == "files.import":
            return work.import_files(d, t, p["paths"])
        if method == "file.locate":
            path = work.locate(d.room(t), p["path"])
            if sys.platform != "darwin":
                return self.reveal(path.parent)
            subprocess.Popen(
                ["/usr/bin/open", "-R", str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return None
        if method == "file.read":
            content = work.read_text(d.room(t), p["path"])
            return dict(
                text=content,
                hash=work.digest(content),
                versions=d.all(
                    "SELECT id,ts FROM file_versions WHERE topic=? AND path=? ORDER BY id DESC LIMIT 40",
                    t,
                    p["path"],
                ),
            )
        if method == "file.version":
            found = d.one(
                "SELECT content,sha FROM file_versions WHERE id=? AND path=? AND topic=?",
                p["id"],
                p["path"],
                t,
            )
            if found:
                return work.read_version(found)
            raise ValueError("该版本不存在。")
        if method == "file.write":
            return work.write_text(d, t, p["path"], p["text"], p["hash"], "user")
        if method == "knowledge.add":
            return knowledge.add(d, t, p["category"], p["body"], p.get("sources", []), p.get("previous"))
        if method == "knowledge.retire":
            return knowledge.retire(d, t, p["id"])
        if method == "knowledge.source":
            return knowledge.source(d, t, p["id"], p["mid"])
        if method == "knowledge.list":
            return knowledge.cards(
                d,
                t,
                p.get("active", True),
                limit=p.get("limit", 120),
                before=p.get("before"),
                category=p.get("category", ""),
            )
        if method == "task.list":
            return d.tasks(
                t,
                active=p.get("active", True),
                before=p.get("before"),
                limit=p.get("limit", 60),
            )
        if method == "task.add":
            return d.add_task(t, p["title"])
        if method == "task.state":
            return d.task_state(t, p["id"], p["state"], p.get("summary", ""))
        if method == "pin":
            return d.pin(t, p["id"], p["on"])
        if method == "split":
            return d.split(t, p["ids"], p["title"])
        if method == "reference":
            return d.reference(t, p["target"], p["ids"])
        if method == "reorder":
            return d.reorder(t, p["target"])
        with self.chat.lock:
            if t in self.chat.active or (method == "link" and p.get("parent") in self.chat.active):
                raise ValueError("请先等待本轮完成或停止讨论，再调整设置。")
            if method == "memory.memo.save":
                return memory.set_memo(d, t, p["member"], p["body"], p["version"], p["scope"])
            if method == "member":
                return d.add_member(
                    t,
                    p["name"],
                    p["provider"],
                    p["model"],
                    p.get("effort", ""),
                    p.get("enabled", True),
                    p.get("id"),
                )
            if method == "reset":
                return d.reset(t, p["id"])
            if method == "edit":
                return d.edit(t, **p["fields"])
            if method == "link":
                return d.link(t, p.get("parent"), p["relation"])
            if method == "decide":
                if type(p["accept"]) is not bool:
                    raise ValueError("请明确选择接受或拒绝。")
                return work.decide(d, t, p["key"], p["accept"])
        raise ValueError("未知的工作台命令。")

    @staticmethod
    def reveal(path):
        if os.name == "nt":
            os.startfile(str(path))
            return
        program = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen(
            [program, str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
