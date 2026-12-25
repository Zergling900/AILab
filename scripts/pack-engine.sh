#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
if [ -f .local/env ]; then . .local/env; fi
mkdir -p .local/checks .local/folder-spec
python3 -m PyInstaller --noconfirm --onedir --log-level WARN --name ailab3-engine \
    --workpath .local/folder-work --specpath .local/folder-spec --distpath .local/folder-dist --paths engine engine/entry.py
xcrun swiftc -O -target "$(uname -m)-apple-macosx13.0" engine/pdf_text.swift -o .local/folder-dist/ailab3-engine/ailab3-pdf
xcrun swiftc -O -target "$(uname -m)-apple-macosx13.0" engine/share_reader.swift -o .local/folder-dist/ailab3-engine/ailab3-share
