#!/usr/bin/env bash
# Build the standalone desktop app into dist/. Needs Python 3.10+ and Node 20.19+.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -q -e ".[build]"
(cd web && npm ci && npm run build)
pyinstaller --noconfirm --clean packaging/terminal.spec
echo "Built. On macOS: open 'dist/Startup Signal Terminal.app'"
