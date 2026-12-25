"""Self-contained import smoke test. Originals, sessions and workspaces are all synthetic."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from check_broker import Client


def pdf_fixture():
    # Two tiny text pages in a PDF 1.4 file, no fonts or documents read from disk.
    parts = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    ]
    for text in (6, 7):
        parts.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 5 0 R >> >> /Contents {text} 0 R >>"
        )
    parts.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for s in ("first-pdf-marker", "second-pdf-marker"):
        line = f"BT /F1 14 Tf 36 90 Td ({s}) Tj ET\n"
        parts.append(f"<< /Length {len(line)} >>\nstream\n{line}endstream")
    data = "%PDF-1.4\n"
    offsets = []
    for i, part in enumerate(parts, 1):
        offsets.append(len(data))
        data += f"{i} 0 obj\n{part}\nendobj\n"
    start = len(data)
    data += "xref\n0 8\n0000000000 65535 f \n"
    data += "".join(f"{n:010} 00000 n \n" for n in offsets)
    data += f"trailer\n<< /Root 1 0 R /Size 8 >>\nstartxref\n{start}\n%%EOF\n"
    return data.encode("ascii")


def fixtures(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "示例论文.pdf").write_bytes(pdf_fixture())
    with ZipFile(folder / "对话选段.zip", "w", ZIP_DEFLATED) as f:
        f.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "title": f"材料讨论 {i}",
                        "messages": [
                            {"role": "user", "content": f"样本编号 S{i}"},
                            {"role": "assistant", "content": "核对实验条件。"},
                        ],
                    }
                    for i in range(1, 10)
                ]
            ),
        )
    (folder / "阅读笔记.md").write_text("# 研究方向\n重点核对样品尺寸。")
    (folder / "实验数据.csv").write_text("sample,t\nS3,12\n")
    old = folder / "旧课题" / ".ailab2"
    (old / "records").mkdir(parents=True, exist_ok=True)
    (old / "group.json").write_text(json.dumps({"title": "旧课题标题", "id": "fixture-only"}))
    (old / "records/1.json").write_text(
        json.dumps({"n": 1, "author": "user", "at": 1710000000, "body": "保留旧编号。"})
    )
    return folder


def check(exe):
    with TemporaryDirectory(prefix="ailab3-imports-") as tmp:
        home = Path(tmp)
        # Never inspect a real profile, even if a test fails.
        os.environ["CODEX_HOME"] = str(home / "synthetic-codex")
        fixture = fixtures(home / "sources")
        c = Client(exe, home)
        try:
            initial = c.call("bootstrap")
            assert Path(initial["dataDir"]).samefile(home)
            assert len(initial["topics"]) == 1

            def load(**args):
                return c.call("import.preview", **args)

            def save(p):
                return c.call("import.commit", token=p["token"], title=p["title"])["id"]

            old = load(paths=[str(fixture / "旧课题")])
            assert old["kind"] == "legacy" and old["topics"][0]["records"] == 1
            oldid = save(old)
            assert c.call("messages", topic=oldid)["messages"][0]["origin"] == 1
            paper = load(paths=[str(fixture / "示例论文.pdf")])
            paperid = save(paper)
            rows = c.call("messages", topic=paperid)["messages"]
            assert [x["body"] for x in rows] == ["first-pdf-marker", "second-pdf-marker"]
            assert rows[-1]["meta"]["imported"]["location"] == "第 2 页"
            export = [str(fixture / "对话选段.zip")]
            menu = load(paths=export)
            assert len(menu["options"]) == 9
            chosen = load(paths=export, choice="3", digest=menu["digest"])
            chatid = save(chosen)
            assert c.call("messages", topic=chatid)["messages"][0]["body"] == "样本编号 S3"
            names = [str(fixture / "阅读笔记.md"), str(fixture / "实验数据.csv")]
            filesid = save(load(paths=names))
            assert len(c.call("messages", topic=filesid)["messages"]) == 2
            body = "我：测试粘贴\nClaude：仅作资料"
            pasted = save(load(text=body))
            assert len(c.call("messages", topic=pasted)["messages"]) == 2
            assert not c.call("usage")
        finally:
            c.close()
        c = Client(exe, home)
        try:
            assert len(c.call("bootstrap")["topics"]) == 6
            assert (
                c.call("messages", topic=paperid, search="second-pdf-marker")["messages"][0]["id"]
                == rows[-1]["id"]
            )
            assert c.call("import.preview", text=body)["existing"] == pasted
            assert not c.call("usage")
            print(
                "PASS: import preview, PDFKit pages, conversation ZIP, multi-file, AILab2, paste, restart, search, duplicate detection, zero model calls"
            )
        finally:
            c.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--engine", type=Path)
    args = p.parse_args()
    check(args.engine.resolve() if args.engine else None)
