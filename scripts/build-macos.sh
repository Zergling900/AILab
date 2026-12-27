#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
if [ -f .local/env ]; then . .local/env; fi
python3 scripts/check_memory.py
node scripts/icon.mjs
bash scripts/pack-engine.sh
pnpm exec tauri build --bundles app
product=src-tauri/target/release/bundle/macos/AILab3.app
# Preserve the Python framework's relative symlinks. No unpacking at launch.
ditto .local/folder-dist/ailab3-engine "$product/Contents/Resources/engine"
python3 scripts/package_macos.py --resources "$product"
codesign --force --deep --sign - "$product"
codesign --verify --deep --strict "$product"
python3 scripts/check_broker.py --engine "$product/Contents/Resources/engine/ailab3-engine"
python3 scripts/check_imports.py --engine "$product/Contents/Resources/engine/ailab3-engine"
python3 scripts/check_appearance.py --engine "$product/Contents/Resources/engine/ailab3-engine"
echo "$PWD/$product"
