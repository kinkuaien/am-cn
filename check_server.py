import asyncio
import sys
import tomllib
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    params = StdioServerParameters(
        command=sys.executable, args=["-X", "utf8", "-B", "server.py"]
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        info = (await client.initialize()).serverInfo
        version = tomllib.loads(Path("pyproject.toml").read_text())["project"][
            "version"
        ]
        tools = await client.list_tools()
        expected = {
            "tracks",
            "list_playlists",
            "new_playlist",
            "rename_playlist",
            "edit_playlist",
            "search_cn",
            "add_catalog_tracks",
        }
        if info.version != version or {t.name for t in tools.tools} != expected:
            raise RuntimeError("MCP 工具列表或版本不匹配")
        print(info.name, info.version, "握手成功，7 个工具可用")


if __name__ == "__main__":
    if sys.platform == "win32":
        from playwright.sync_api import sync_playwright

        from webplayer import channel

        with sync_playwright() as driver:
            print("浏览器驱动可用", driver.chromium.name, "登录浏览器", channel())
    asyncio.run(check())
