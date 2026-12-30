import json
import os
import re
import subprocess
import sys
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

import catalog
import online
from bridge import _escape_for_applescript, create_playlist, run_applescript

WEB = sys.platform == "win32" or os.getenv("AM_CN_BACKEND") == "web"

if sys.platform == "win32":
    import msvcrt

    from webplayer import storage
else:
    import fcntl

if WEB:
    from webplayer import invoke

mcp = FastMCP(
    "am-cn",
    instructions="管理 Apple Music 国区歌单。Windows 使用网页登录后的云端 ID，Mac 默认使用本机 ID。对于资料库外歌曲，用 search_cn 取得国区歌曲编号后调用 add_catalog_tracks，逐首核对 results。资料库及订阅歌单的歌曲 ID 可直接用 edit_playlist。结果未确认时请先回读，勿重复写入。",
)
mcp._mcp_server.version = tomllib.loads(
    Path(__file__).with_name("pyproject.toml").read_text()
)["project"]["version"]


@contextmanager
def writing():
    # Different Codex sessions may launch separate stdio servers.
    if sys.platform == "win32":
        path = storage() / "session.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a+b") as guard:
            guard.seek(0)
            try:
                msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("另一个会话正在访问音乐服务，请稍后再试") from exc
            try:
                yield
            finally:
                guard.seek(0)
                msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
        return
    with open(__file__, "rb") as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("另一个会话正在编辑音乐歌单，请完成后再试") from exc
        yield


def read(pid=""):
    for delay in (0, 0.25, 0.75):
        if delay:
            time.sleep(delay)
        try:
            return _read_once(pid)
        except RuntimeError as exc:
            if "列表已变化，请重试" not in str(exc) or delay == 0.75:
                raise


def _read_once(pid=""):
    proc = subprocess.run(
        [
            "/usr/bin/osascript",
            "-l",
            "JavaScript",
            str(Path(__file__).with_name("read.js")),
            pid,
        ],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip())
    return json.loads(proc.stdout)


def valid(pid):
    if not re.fullmatch("[0-9A-F]{16}", pid):
        raise ValueError("请使用本机资料库的 16 位 ID，不能使用国区目录 ID")
    return pid


def check_name(name):
    if not name.strip() or len(name) > 180 or not name.isprintable():
        raise ValueError("名称为空、过长或含控制字符")
    if any(p["name"].casefold() == name.casefold() for p in read()):
        raise ValueError("已有同名列表，请换名")


def target(pid):
    if not any(p["id"] == valid(pid) and p["ordinary"] for p in read()):
        raise ValueError("仅支持普通用户歌单")
    return f'set dest to first user playlist whose persistent ID is "{pid}"'


def execute(body):
    ok, msg = run_applescript('tell application "Music"\n' + body + "\nend tell")
    if not ok:
        raise RuntimeError(msg)
    return msg


@mcp.tool()
def list_playlists() -> list[dict]:
    """列出 Apple Music 歌单。ordinary 表示普通列表，订阅列表可能仍为只读。"""
    if WEB:
        with writing():
            return invoke("list_playlists")
    return read()


@mcp.tool()
def tracks(
    query: str = "",
    playlist_id: str = "",
    offset: int = 0,
    limit: int = 50,
    include_subscriptions: bool = False,
) -> dict:
    """分页浏览或按空格分词搜索资料库。指定 playlist_id 时仅查该列表，返回本平台的歌曲 ID。include_subscriptions 可搜索已订阅歌单中的资料库外歌曲，结果可用于 edit_playlist。"""
    if WEB:
        with writing():
            return invoke(
                "tracks",
                query=query,
                playlist_id=playlist_id,
                offset=offset,
                limit=limit,
                include_subscriptions=include_subscriptions,
            )
    rows = read(valid(playlist_id) if playlist_id else "library")
    if include_subscriptions:
        if playlist_id:
            raise ValueError("指定单个用户歌单时不支持同时跨订阅搜索")
        known = {r["id"] for r in rows}
        rows.extend(r for r in read("subscriptions") if r["id"] not in known)
    words = query.casefold().split()
    hits = [
        r
        for r in rows
        if all(w in " ".join(str(v) for v in r.values()).casefold() for w in words)
    ]
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset ≥ 0，limit 为 1–200")
    return {"total": len(hits), "items": hits[offset : offset + limit]}


@mcp.tool()
def new_playlist(name: str) -> dict:
    """创建空白普通歌单，返回本平台歌单 ID。Windows 为 p. 开头的云端 ID，Mac 默认是 16 位本地 ID。"""
    if WEB:
        with writing():
            return invoke("new_playlist", name=name)
    with writing():
        check_name(name)
        ok, pid = create_playlist(name)
        if not ok:
            raise RuntimeError(pid)
        return next(p for p in read() if p["id"] == pid)


@mcp.tool()
def rename_playlist(playlist_id: str, name: str) -> dict:
    """按歌单 ID 重命名用户自己的普通歌单。"""
    if WEB:
        with writing():
            return invoke("rename_playlist", playlist_id=playlist_id, name=name)
    with writing():
        check_name(name)
        execute(
            target(playlist_id)
            + '\nset name of dest to "'
            + _escape_for_applescript(name)
            + '"'
        )
        result = next(p for p in read() if p["id"] == playlist_id)
        if result["name"] != name:
            raise RuntimeError("未确认改名，请刷新")
        return result


@mcp.tool()
def edit_playlist(
    playlist_id: str, action: Literal["add", "remove"], track_ids: list[str]
) -> dict:
    """按 tracks 返回的歌曲 ID 增减 1–25 首。Windows 可添加 i. 或 a. 开头的歌曲，移出时请从目标歌单读取 i. 开头的编号。跳过已存在的添加，不删除资料库歌曲。"""
    if WEB:
        with writing():
            return invoke(
                "edit_playlist",
                playlist_id=playlist_id,
                action=action,
                track_ids=track_ids,
            )
    with writing():
        dest = target(playlist_id)
        if not 1 <= len(track_ids) <= 25:
            raise ValueError("每批 1–25 首")
        ids = list(dict.fromkeys(map(valid, track_ids)))
        before = [r["id"] for r in read(playlist_id)]
        todo = [i for i in ids if (i in before) == (action == "remove")]
        sources = {}
        if action == "add" and todo:
            missing = set(todo) - {r["id"] for r in read("library")}
            if missing:
                sources = {
                    r["id"]: valid(r["subscription_id"])
                    for r in read("subscriptions")
                    if r["id"] in missing
                }
                if missing - set(sources):
                    raise ValueError(
                        "资料库与订阅歌单中均未找到该本地 ID。在线曲目请用 add_catalog_tracks"
                    )
        error = None
        for i in todo:
            if action == "add":
                src = (
                    f'(first subscription playlist whose persistent ID is "{sources[i]}")'
                    if i in sources
                    else "library playlist 1"
                )
                cmd = f'duplicate (first track of {src} whose persistent ID is "{i}") to dest'
            else:
                cmd = f'delete (first track of dest whose persistent ID is "{i}")'
            try:
                execute(dest + "\n" + cmd + '\nreturn "ok"')
            except RuntimeError as exc:
                error = str(exc)
                break
        if sources:
            time.sleep(2.1)
        after = [r["id"] for r in read(playlist_id)]
        changed = [
            i
            for i in todo
            if after.count(i) - before.count(i) == (1 if action == "add" else -1)
        ]
        return {
            "changed": changed,
            "skipped": [i for i in ids if i not in todo],
            "unverified": [i for i in todo if i not in changed],
            "error": error,
            "total": len(after),
        }


@mcp.tool()
def search_cn(query: str) -> list[dict]:
    """按关键词搜索国区在线歌曲。将 catalog_id 或分享链接交给 add_catalog_tracks，勿当作本地 ID。"""
    return catalog.search(query)


@mcp.tool()
def add_catalog_tracks(
    playlist_id: str, catalog_ids: list[str], dry_run: bool = False
) -> dict:
    """将国区在线歌曲直接加入用户指定的普通歌单，无需先收藏。每批 1–5 个十进制歌曲 ID 或国区歌曲链接。dry_run=True 只检查元数据、权限和重复项。Mac 会打开歌曲页，Windows 使用独立浏览器会话。仅 added 表示回读确认，unverified 请先查歌单，勿盲目重试。"""
    if WEB:
        with writing():
            return invoke(
                "add_catalog_tracks",
                playlist_id=playlist_id,
                catalog_ids=catalog_ids,
                dry_run=dry_run,
            )
    with writing():
        return online.add(read, valid(playlist_id), catalog_ids, dry_run)


if __name__ == "__main__":
    mcp.run()
