"""Verify an immutable, public release in a clean Windows installation.

The installer and client both run with an isolated CODEX_HOME. No Apple sign-in,
account data, private credentials, or write operations are needed.
"""

import asyncio
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path
from urllib.request import urlopen

VERSION = "0.3.0"
SHA256 = "74989e7c29645e2b8f6933e9c6d5c496442d30b663460cc10659510d2c75ee20"
URL = f"https://github.com/kinkuaien/am-cn/releases/download/v{VERSION}/am-cn-v{VERSION}-windows.zip"
CODEX = "0.179.0"


def download(root):
    archive = root / "release.zip"
    with urlopen(URL, timeout=45) as response, archive.open("wb") as output:
        shutil.copyfileobj(response, output)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != SHA256:
        raise RuntimeError("Release checksum mismatch, refusing to install")
    print("Verified Windows release", VERSION, digest)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(root)
    app = root / f"国区音乐 MCP v{VERSION}"
    metadata = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))
    if metadata["project"]["version"] != VERSION:
        raise RuntimeError("Incorrect package version")
    return app


def run(*args, cwd, env):
    subprocess.run(
        args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, timeout=300, check=True
    )


def install(root):
    app = download(root)
    config = root / "codex"
    config.mkdir()
    env = {**os.environ, "CODEX_HOME": str(config), "PYTHONUTF8": "1"}
    env.pop("AM_CN_BROWSER", None)
    print("Running install.cmd --check without registration")
    run("cmd.exe", "/d", "/c", "install.cmd", "--check", cwd=app, env=env)
    if (config / "config.toml").exists():
        raise RuntimeError("--check changed the Codex configuration")

    npm = shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("The test requires npm on PATH")
    run(
        npm,
        "install",
        "--prefix",
        str(root),
        "--no-audit",
        "--no-fund",
        "--ignore-scripts",
        f"@openai/codex@{CODEX}",
        cwd=root,
        env=env,
    )
    env["PATH"] = str(root / "node_modules" / ".bin") + os.pathsep + env["PATH"]
    env["AM_CN_BROWSER"] = "chrome"
    print("Running install.cmd with isolated Codex registration")
    run("cmd.exe", "/d", "/c", "codex.cmd", "--version", cwd=app, env=env)
    run("cmd.exe", "/d", "/c", "install.cmd", cwd=app, env=env)
    # Test the released files and their own dependencies, never the checkout.
    run(
        app / ".venv/Scripts/python.exe",
        "-I",
        "-X",
        "utf8",
        "-u",
        "-B",
        Path(__file__).resolve(),
        "--installed",
        cwd=app,
        env=env,
    )


class InstalledTests(unittest.TestCase):
    def test_registered_server(self):
        self.assertEqual(sys.version_info[:2], (3, 12))
        config = Path(os.environ["CODEX_HOME"]) / "config.toml"
        entry = tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"][
            "am-cn"
        ]
        self.assertEqual(Path(entry["command"]), Path(sys.executable))
        self.assertEqual(
            entry["args"], ["-X", "utf8", "-B", str(Path.cwd() / "server.py")]
        )
        self.assertEqual(entry["env"]["AM_CN_BROWSER"], "chrome")
        asyncio.run(self.probe(entry))

    async def probe(self, entry):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        # Point the MCP subprocess at a fresh, empty profile root.
        with tempfile.TemporaryDirectory() as local:
            params = StdioServerParameters(
                command=entry["command"],
                args=entry["args"],
                env={**entry["env"], "LOCALAPPDATA": local},
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                info = (await client.initialize()).serverInfo
                self.assertEqual((info.name, info.version), ("am-cn", VERSION))
                self.assertEqual(len((await client.list_tools()).tools), 7)
                locked = await client.call_tool("list_playlists", {})
                self.assertTrue(locked.isError)
                self.assertIn("login.cmd", locked.content[0].text)
                print("MCP registration, 7 tools and signed-out guard verified")
                result = await client.call_tool("search_cn", {"query": "晴天 周杰伦"})
                self.assertFalse(
                    result.isError, result.content[0].text if result.isError else ""
                )
                rows = [json.loads(block.text) for block in result.content]
                self.assertTrue(
                    any(
                        r["name"] == "晴天"
                        and r["catalog_id"].isdigit()
                        and r["url"].startswith("https://music.apple.com/cn/")
                        for r in rows
                    )
                )
                print("Live CN catalog search verified through MCP")

    def test_signed_out_browsers(self):
        from playwright.sync_api import sync_playwright

        import webplayer

        with sync_playwright() as driver:
            for browser in ("msedge", "chrome"):
                with (
                    self.subTest(browser=browser),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    context = driver.chromium.launch_persistent_context(
                        directory,
                        channel=browser,
                        headless=True,
                        locale="zh-CN",
                        chromium_sandbox=True,
                        no_viewport=True,
                        timeout=30000,
                    )
                    try:
                        page = context.pages[0] if context.pages else context.new_page()
                        page.route(
                            "**/v1/me/library/**", lambda route: route.continue_()
                        )
                        response = page.goto(
                            webplayer.HOME, wait_until="domcontentloaded", timeout=30000
                        )
                        self.assertTrue(response and response.ok)
                        self.assertTrue(
                            page.url.startswith("https://music.apple.com/cn/")
                        )
                        self.assertFalse(page.evaluate(webplayer.READY))
                        with self.assertRaises(webplayer.RequestError) as exc:
                            webplayer.MusicKit(page)("get", "/v1/me/storefront")
                        self.assertEqual(exc.exception.status, 401)
                        print(
                            browser,
                            "loaded Apple Music CN and refused signed-out access",
                        )
                    finally:
                        context.close()


def main():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Run on Windows x64")
    if sys.argv[1:] == ["--installed"]:
        sys.path.insert(0, str(Path.cwd()))
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    print(platform.platform(), platform.machine(), os.environ.get("ImageVersion", ""))
    with tempfile.TemporaryDirectory(prefix="amcn-") as directory:
        install(Path(directory))


if __name__ == "__main__":
    main()
