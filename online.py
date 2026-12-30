"""Catalog-to-playlist operations. A UI click is not evidence of a successful write."""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from catalog import key, norm, resolve, song_id

BINARY = Path(__file__).resolve().with_name("playlist-menu")
MAX_BATCH = 5


def menu(song=None, destination=None, pid=None):
    args = [str(BINARY)]
    payload = None
    if song is None:
        args.append("--check")
    else:
        payload = json.dumps(
            {
                "catalogID": song["catalog_id"],
                "title": song["name"],
                "artists": song.get("_artists", [song["artist"]]),
                "album": song["album"],
                "playlist": destination,
                "playlistID": pid,
            }
        )
    try:
        output = subprocess.run(
            args, input=payload, text=True, timeout=18, capture_output=True, check=True
        )
        response = json.loads(output.stdout)
        return response["status"], response["detail"]
    except FileNotFoundError:
        return "blocked", "尚未编译播放列表助手，请按 README 安装"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return "unknown", "音乐界面助手超时或异常，请先回读目标歌单"


def destination_name(read, pid):
    lists = read()
    target = next((p for p in lists if p["id"] == pid and p["ordinary"]), None)
    if target is None:
        raise ValueError("仅支持可编辑的普通用户歌单")
    name = target["name"]
    if not name or sum(norm(p["name"]) == norm(name) for p in lists) != 1:
        raise ValueError(
            "存在同名或空名称歌单，无法安全选择菜单。请先按 ID 将目标歌单改为唯一名称"
        )
    return name


def find(rows, song):
    expected = {
        key({**song, "artist": a}) for a in song.get("_artists", [song["artist"]])
    }
    return [t for t in rows if key(t) in expected]


def verify(read, pid, song, before_ids, wait=8.0):
    # Music.app updates asynchronously, and a change can disappear on reconciliation.
    deadline = time.monotonic() + wait
    while True:
        rows = read(pid)
        matches = [r for r in find(rows, song) if r["id"] not in before_ids]
        if len(matches) == 1:
            candidate = matches[0]["id"]
            time.sleep(2.1)
            current = find(read(pid), song)
            if len(current) == 1 and current[0]["id"] == candidate:
                return candidate
            return None
        if len(matches) > 1 or time.monotonic() >= deadline:
            return None
        time.sleep(0.4)


def checked_lookup(cid):
    try:
        return resolve(cid)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        return {"catalog_id": cid, "status": "failed", "reason": str(exc)}


def add(read, pid, values, dry_run):
    if not 1 <= len(values) <= MAX_BATCH:
        raise ValueError(f"一次处理 1–{MAX_BATCH} 首国区歌曲")
    start = time.monotonic()
    # Validate the complete input before opening Music or writing anything.
    ids = [song_id(value) for value in values]
    ordered = list(dict.fromkeys(ids))
    name = destination_name(read, pid)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(checked_lookup, ordered))
    ready, reason = menu()
    existing = read(pid)
    library_before = {r["id"] for r in read("library")}
    stop = None
    for row in results:
        if row.get("status"):
            continue
        if stop or time.monotonic() - start > 32:
            row.update(
                status="not_attempted", reason=stop or "本批时间接近上限，请单独继续"
            )
            continue
        submitted = False
        try:
            if not dry_run:
                if destination_name(read, pid) != name:
                    raise ValueError("目标已改名，已停止")
                existing = read(pid)
            present = find(existing, row)
            if present:
                row.update(
                    status="skipped",
                    reason="目标已有相同曲名、艺人及专辑",
                    track_id=present[0]["id"],
                )
                continue
            if ready != "ready":
                row.update(status="blocked", reason=reason)
                continue
            if dry_run:
                row.update(status="planned")
                continue
            before = {r["id"] for r in existing}
            state, detail = menu(row, name, pid)
            if state == "blocked":
                row.update(status="blocked", reason=detail)
                continue
            submitted = True
            local_id = verify(read, pid, row, before)
            if not local_id:
                stop = "无法确认上次写入，请先查看歌单，避免重复添加"
                row.update(status="unverified", reason=stop)
                continue
            row.update(status="added", track_id=local_id)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            row.update(status="unverified" if submitted else "failed", reason=str(exc))
            stop = "读取或确认目标时失败，已停止本批操作"
    # Never undo a change in the user's library, even if their own Music preferences
    # add playlist songs there. Report that observable side effect separately.
    summary = {
        "playlist_id": pid,
        "playlist_name": name,
        "dry_run": dry_run,
        "results": results,
        "duplicate_inputs": len(ids) - len(ordered),
        "accessibility_ready": ready == "ready",
    }
    if not dry_run and any(r["status"] in ("added", "unverified") for r in results):
        try:
            final = read(pid)
            for row in results:
                if row["status"] == "added" and not any(
                    r["id"] == row["track_id"] for r in final
                ):
                    row.update(
                        status="unverified",
                        reason="最终回读未找到已添加歌曲，请先检查同步状态",
                    )
            library_after = {r["id"] for r in read("library")}
            for row in results:
                if row.get("track_id"):
                    row["new_in_library"] = row["track_id"] in (
                        library_after - library_before
                    )
            summary["playlist_size"] = len(final)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            summary["warning"] = "末次复核失败，已保留每首歌曲的前两次回读结果"
    for row in results:
        row.pop("_artists", None)
    summary["added_count"] = sum(r["status"] == "added" for r in results)
    return summary
