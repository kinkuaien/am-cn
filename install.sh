#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in ""|--check) ;; *) echo "bash install.sh [--check]"; exit 2;; esac
[[ "$(uname)" == Darwin ]] || { echo '需要 macOS'; exit 1; }
command -v uv >/dev/null || { echo '请先安装 uv'; exit 1; }
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
uv sync --locked --python 3.12
xcrun swiftc -O PlaylistMenu.swift -o playlist-menu
.venv/bin/python -B -m unittest discover -s tests
.venv/bin/python -B check_server.py
if [[ "${1:-}" != --check ]]; then
  codex mcp add am-cn -- "$PWD/.venv/bin/python" -B "$PWD/server.py"
  codex mcp get am-cn
fi
