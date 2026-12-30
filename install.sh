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
.venv/bin/python -B - <<'PY'
import asyncio
import sys
import tomllib
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    params = StdioServerParameters(command=sys.executable, args=["-B", "server.py"])
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        info = (await client.initialize()).serverInfo
        version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
        tools = await client.list_tools()
        assert info.version == version and len(tools.tools) == 7
        print(info.name, info.version, "握手成功，7 个工具可用")


asyncio.run(check())
PY
if [[ "${1:-}" != --check ]]; then
  codex mcp add am-cn -- "$PWD/.venv/bin/python" -B "$PWD/server.py"
  codex mcp get am-cn
fi
