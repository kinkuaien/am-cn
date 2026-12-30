"""Build both installers from the current commit with an explicit file list."""

import argparse
import io
import subprocess
import tomllib
import zipfile
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COMMON = (
    "README.md",
    "CHANGELOG.md",
    "LICENSE.upstream",
    "LICENSE.web",
    "CONTRIBUTING.md",
    "AGENTS.md",
    "pyproject.toml",
    "uv.lock",
    "server.py",
    "bridge.py",
    "catalog.py",
    "online.py",
    "webplayer.py",
    "cloud.py",
    "check_server.py",
    "tests/test_catalog.py",
    "tests/test_sync.py",
    "tests/test_cloud.py",
    "tests/test_webplayer.py",
)
PLATFORMS = {
    "Windows": ("install.cmd", "login.cmd"),
    "macOS": ("install.sh", "read.js", "PlaylistMenu.swift"),
}
LAUNCHER = b'#!/bin/bash\nset -eu\ncd "$(dirname "$0")"\nexec /bin/bash install.sh\n'


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO)


def bundle(name, platform, files, date):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for path in (
            *COMMON,
            *PLATFORMS[platform],
            *(["安装.command"] if platform == "macOS" else []),
        ):
            raw = files[path]
            if path.endswith(".cmd"):
                raw = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            item = zipfile.ZipInfo(name + "/" + path, date)
            item.create_system = 3
            item.external_attr = (
                0o100755 if path.endswith((".sh", ".command")) else 0o100644
            ) << 16
            package.writestr(item, raw, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(buffer) as check:
        if check.testzip() is not None:
            raise ValueError("安装包完整性检查失败")
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the two new ZIPs")
    output = parser.parse_args().output.resolve()
    commit = git("rev-parse", "HEAD").decode().strip()
    timestamp = int(git("show", "-s", "--format=%ct", commit))
    date = datetime.fromtimestamp(timestamp, UTC).timetuple()[:6]
    paths = (*COMMON, *PLATFORMS["Windows"], *PLATFORMS["macOS"])
    files = {path: git("show", f"{commit}:{path}") for path in paths}
    files["安装.command"] = LAUNCHER
    config = tomllib.loads(files["pyproject.toml"].decode())["project"]
    lock = tomllib.loads(files["uv.lock"].decode())
    version = config["version"]
    name = f"国区音乐 MCP v{version}"
    if (
        [p["version"] for p in lock["package"] if p["name"] == config["name"]]
        != [version]
        or not files["README.md"].decode().startswith("# " + name + "\n")
        or not files["CHANGELOG.md"]
        .decode()
        .startswith("# 更新日志\n\n## " + name + "（")
    ):
        raise SystemExit("版本不一致，请检查项目、锁文件、README 与 CHANGELOG")
    targets = {platform: output / f"{name} {platform}.zip" for platform in PLATFORMS}
    if any(p.exists() for p in targets.values()):
        raise SystemExit("目标目录已存在同名安装包，请使用空目录")
    archives = {
        p: bundle(name, platform, files, date) for platform, p in targets.items()
    }
    output.mkdir(parents=True, exist_ok=True)
    print(commit)
    for path, data in archives.items():
        with path.open("xb") as stream:
            stream.write(data)
        print(path.name)


if __name__ == "__main__":
    main()
