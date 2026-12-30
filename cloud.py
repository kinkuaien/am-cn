"""Cloud playlist operations over the signed-in Apple Music web player."""

import re
import time
from collections import Counter, deque

import catalog

PL = "/v1/me/library/playlists"
SONGS = "/v1/me/library/songs"


class RequestError(RuntimeError):
    def __init__(self, status):
        self.status = status
        message = {
            401: "登录失效，请重新运行 login.cmd",
            403: "无操作权限，请检查订阅、地区和歌单权限",
            404: "未找到歌曲或歌单",
            429: "Apple Music 请求过多，请稍后再试",
            0: "未能确认 Apple Music 响应，请检查网络或登录状态",
        }.get(status, "Apple Music 请求失败")
        super().__init__(f"{message}（{status}）")


def uid(value, prefix="p"):
    if not isinstance(value, str) or not re.fullmatch(
        prefix + r"\.[A-Za-z0-9_-]{1,128}", value
    ):
        raise ValueError("需要 Windows 云端 ID，请用 list_playlists 或 tracks 获取")
    return value


def track_id(value, action):
    # Non-library tracks in a subscription use a.<catalog number>. Only
    # accept these as sources. Removal always needs the destination's own ID.
    if (
        action == "add"
        and isinstance(value, str)
        and value.startswith("a.")
        and catalog.DIGITS.fullmatch(value[2:])
    ):
        return value
    return uid(value, "i")


def song(row):
    cid = str(row.get("catalog_id") or "")
    return {
        "id": row["id"],
        "name": row.get("name", ""),
        "artist": row.get("artist", ""),
        "album": row.get("album", ""),
        "catalog_id": cid if catalog.DIGITS.fullmatch(cid) else None,
        "type": row.get("type"),
    }


def playlist(row):
    editable = row.get("canEdit") is True and not row.get("collaboration")
    return {"id": row["id"], "name": row.get("name", ""), "ordinary": editable}


class Library:
    def __init__(self, request):
        self.request = request

    def pages(self, path, limit=100):
        rows = []
        total = None
        while True:
            page = self.request("get", f"{path}?limit={limit}&offset={len(rows)}")
            items = page["data"]
            if page.get("total") is not None:
                if total is not None and total != page["total"]:
                    raise RuntimeError("云端列表在读取时发生变化，请重新查询")
                total = page["total"]
            rows.extend(items)
            if not page.get("next"):
                if total is not None and len(rows) != total:
                    raise RuntimeError("云端列表在读取时发生变化，请重新查询")
                return rows
            if not items or len(rows) > 100000:
                raise RuntimeError("分页异常，未使用不完整的资料库")

    def scan(self, paths):
        """Bound concurrent GETs and keep source/page order. Never parallelize writes."""
        pending = deque((path, 0) for path in paths)
        rows = {path: [] for path in paths}
        totals = {}
        while pending:
            group = [pending.popleft() for _ in range(min(4, len(pending)))]
            urls = [f"{path}?limit=100&offset={off}" for path, off in group]
            pages = self.request.read_pages(urls)
            if len(pages) != len(group):
                raise RuntimeError("资料库返回的页数不完整")
            for (path, off), page in zip(group, pages, strict=True):
                data = page["data"]
                total = page.get("total")
                if not isinstance(total, int) or not 0 <= total <= 100000:
                    raise RuntimeError("资料库缺少可靠的曲目数量")
                if off == 0:
                    totals[path] = total
                    pending.extend((path, i) for i in range(100, total, 100))
                if (
                    totals[path] != total
                    or len(rows[path]) != off
                    or len(data) != min(100, total - off)
                ):
                    raise RuntimeError("资料库同步中，未使用不完整的分页结果")
                rows[path].extend(song(t) for t in data)
        return rows

    def list_playlists(self):
        return [playlist(r) for r in self.pages(PL) if r["type"] == "library-playlists"]

    def target(self, pid, write=False):
        rows = self.request("get", f"{PL}/{uid(pid)}")["data"]
        if (
            len(rows) != 1
            or rows[0]["id"] != pid
            or rows[0]["type"] != "library-playlists"
        ):
            raise RuntimeError("无法核对目标歌单")
        result = playlist(rows[0])
        if write and not result["ordinary"]:
            raise ValueError("仅可编辑自己有写权限的普通歌单")
        return result

    def contents(self, pid, limit=100):
        path = f"{PL}/{uid(pid)}"
        try:
            return [song(row) for row in self.pages(path + "/tracks", limit)]
        except RequestError as exc:
            if exc.status != 404:
                raise
            # An empty relationship may return 404, as may a stale cache entry.
            # Confirm the playlist itself still exists and check the embedded tracks.
            embedded = self.request("get", path + "?include=tracks")
            tracks = embedded["data"]
            if embedded.get("next") or embedded.get("total", len(tracks)) != len(
                tracks
            ):
                return [song(row) for row in self.pages(path + "/tracks", 89)]
            return [song(row) for row in tracks]

    def check_name(self, name):
        if not name.strip() or len(name) > 180 or not name.isprintable():
            raise ValueError("歌单名称为空、过长或包含控制字符")
        if any(
            catalog.norm(p["name"]) == catalog.norm(name) for p in self.list_playlists()
        ):
            raise ValueError("已有同名歌单")

    def new_playlist(self, name):
        self.check_name(name)
        pid = None
        try:
            created = self.request(
                "post", PL, {"attributes": {"name": name, "isPublic": False}}
            )
            if created.get("data"):
                pid = uid(created["data"][0]["id"])
        except RequestError as exc:
            if exc.status:
                raise
        return self.verify_name(pid, name)

    def rename_playlist(self, playlist_id, name):
        pid = uid(playlist_id)
        self.target(pid, True)
        self.check_name(name)
        try:
            self.request("patch", PL + "/" + pid, {"attributes": {"name": name}})
        except RequestError as exc:
            if exc.status:
                raise
        return self.verify_name(pid, name)

    def verify_name(self, pid, name):
        for delay in (0.3, 1, 2, 3):
            time.sleep(delay)
            try:
                rows = [self.target(pid)] if pid else self.list_playlists()
            except RequestError as exc:
                if exc.status == 404:
                    continue
                raise RuntimeError(
                    "请求已提交，无法回读歌单。请先查列表，不要重复提交"
                ) from exc
            matches = [p for p in rows if p["name"] == name and p["ordinary"]]
            if len(matches) == 1:
                return matches[0]
        raise RuntimeError("暂未确认歌单名，请先查列表，不要重复创建或改名")

    def tracks(
        self, query="", playlist_id="", offset=0, limit=50, include_subscriptions=False
    ):
        if offset < 0 or not 1 <= limit <= 200:
            raise ValueError("offset ≥ 0，limit 为 1–200")
        if playlist_id and include_subscriptions:
            raise ValueError("不能同时指定歌单和跨订阅搜索")
        words = query.casefold().split()
        path = f"{PL}/{uid(playlist_id)}/tracks" if playlist_id else SONGS
        # One or two calls for an ordinary page, even in very large libraries.
        if not words and not include_subscriptions:
            result = []
            total = None
            while len(result) < limit:
                n = min(100, limit - len(result))
                try:
                    page = self.request(
                        "get", f"{path}?limit={n}&offset={offset + len(result)}"
                    )
                except RequestError as exc:
                    if exc.status != 404:
                        raise
                    break
                if not isinstance(page.get("total"), int):
                    break
                if total is not None and page["total"] != total:
                    raise RuntimeError("资料库已变化，请重新查询")
                total = page["total"]
                result.extend(song(r) for r in page["data"])
                if not page.get("next") or len(result) >= limit:
                    if len(result) != max(0, min(total - offset, limit)):
                        raise RuntimeError("资料库分页不完整，请重新查询")
                    return {"total": total, "items": result}
                if not page["data"]:
                    raise RuntimeError("无法可靠翻页")
        if playlist_id:
            rows = self.contents(playlist_id)
        else:
            sources = {}
            if include_subscriptions:
                for p in self.pages(PL):
                    if (
                        p.get("type") == "library-playlists"
                        and p.get("canEdit") is False
                        and p.get("global_id")
                    ):
                        sources[f"{PL}/{uid(p['id'])}/tracks"] = p["id"]
            pages = self.scan([SONGS, *sources])
            rows = pages[SONGS]
            seen = {r["id"] for r in rows}
            seen_catalog = {r["catalog_id"] for r in rows if r["catalog_id"]}
            for path, source in sources.items():
                for r in pages[path]:
                    if r["id"] not in seen and r["catalog_id"] not in seen_catalog:
                        seen.add(r["id"])
                        if r["catalog_id"]:
                            seen_catalog.add(r["catalog_id"])
                        rows.append({**r, "subscription_id": source})
        if words:
            rows = [
                r
                for r in rows
                if all(
                    w in " ".join(str(v) for v in r.values()).casefold() for w in words
                )
            ]
        return {"total": len(rows), "items": rows[offset : offset + limit]}

    def submit(self, method, path, body=None):
        # MusicKit can reject an empty 204 response while decoding JSON.
        # A lost acknowledgement must never cause a second write.
        try:
            self.request(method, path, body)
        except RequestError as exc:
            if exc.status:
                raise

    @staticmethod
    def matches(row, item):
        if row["id"] == item["id"]:
            return True
        if row.get("catalog_id") and item.get("catalog_id"):
            return row["catalog_id"] == item["catalog_id"]
        return all(catalog.key(item)) and catalog.key(row) == catalog.key(item)

    def append(self, pid, before, todo):
        data = []
        for track in todo:
            if track["id"].startswith("a."):
                if track["catalog_id"] != track["id"][2:]:
                    raise ValueError("无法核对订阅歌曲的国区编号，未执行添加")
                data.append({"id": track["catalog_id"], "type": "songs"})
            else:
                data.append({"id": track["id"], "type": track["type"]})
        payload = {"data": data}
        self.submit("post", f"{PL}/{pid}/tracks", payload)
        old = Counter(t["id"] for t in before)
        for limit, delay in enumerate((0.6, 1.3, 2.5, 4), 91):
            time.sleep(delay)
            try:
                after = self.contents(pid, limit)
            except RuntimeError:
                return {}, None
            current = Counter(t["id"] for t in after)
            if old - current:
                return {}, len(after)
            added = [r for r in after if r["id"] not in old]
            confirmed = {}
            for t in todo:
                matches = [r for r in added if self.matches(r, t)]
                if (
                    len(matches) == 1
                    and sum(self.matches(matches[0], candidate) for candidate in todo)
                    == 1
                ):
                    confirmed[t["id"]] = matches[0]["id"]
            if len(confirmed) == len(todo):
                break
        return confirmed, len(after)

    def add_catalog_tracks(self, playlist_id, catalog_ids, dry_run=False):
        if not 1 <= len(catalog_ids) <= 5:
            raise ValueError("每批 1–5 首国区歌曲")
        ids = list(dict.fromkeys(catalog.song_id(x) for x in catalog_ids))
        pid = uid(playlist_id)
        dest = self.target(pid, True)
        data = self.request("get", "/v1/catalog/cn/songs?ids=" + ",".join(ids))["data"]
        catalog_rows = {
            t["id"]: song(t) for t in data if t["type"] == "songs" and t["id"] in ids
        }
        before = self.contents(pid)
        results = []
        todo = []
        for cid in ids:
            detail = {"catalog_id": cid, "url": catalog.ROOT + "song/" + cid}
            results.append(detail)
            track = catalog_rows.get(cid)
            if not track or not track["name"]:
                detail.update(status="failed", reason="国区未找到指定歌曲")
                continue
            track["catalog_id"] = cid
            detail.update({k: track[k] for k in ("name", "artist", "album")})
            match = next((r for r in before if self.matches(r, track)), None)
            if match:
                detail.update(
                    status="skipped", track_id=match["id"], reason="目标已有该曲目"
                )
            else:
                detail["status"] = "planned"
                todo.append(track)
        size = len(before)
        if todo and not dry_run:
            confirmed, size = self.append(pid, before, todo)
            for detail in results:
                if detail["status"] == "planned":
                    tid = confirmed.get(detail["catalog_id"])
                    if tid:
                        detail.update(status="added", track_id=tid)
                    else:
                        detail.update(
                            status="unverified",
                            reason="未确认写入，请先查看歌单，切勿重复提交",
                        )
        return {
            "playlist_id": pid,
            "playlist_name": dest["name"],
            "dry_run": dry_run,
            "results": results,
            "added_count": sum(r["status"] == "added" for r in results),
            "playlist_size": size,
            "duplicate_inputs": len(catalog_ids) - len(ids),
        }

    def edit_playlist(self, playlist_id, action, track_ids):
        if not 1 <= len(track_ids) <= 25 or action not in ("add", "remove"):
            raise ValueError("每批操作 1–25 首，只支持 add 或 remove")
        ids = list(dict.fromkeys(track_id(i, action) for i in track_ids))
        pid = uid(playlist_id)
        self.target(pid, True)
        before = self.contents(pid)
        present = Counter(t["id"] for t in before)
        changed = []
        skipped = []
        size = len(before)
        error = None
        if action == "add":
            missing = [i for i in ids if i not in present]
            skipped = [i for i in ids if i in present]
            if missing:
                data = self.request("get", SONGS + "?ids=" + ",".join(missing))["data"]
                lookup = {
                    t["id"]: song(t) for t in data if t["type"] == "library-songs"
                }
                todo = []
                for i in missing:
                    if i not in lookup:
                        raise ValueError(
                            "不是可用的云端歌曲 ID，未收藏歌曲可用 catalog_id 调用 add_catalog_tracks"
                        )
                    if any(self.matches(r, lookup[i]) for r in before + todo):
                        skipped.append(i)
                    else:
                        todo.append(lookup[i])
                if todo:
                    matches, size = self.append(pid, before, todo)
                    changed = list(matches)
        else:
            skipped = [i for i in ids if i not in present]
            for t in before:
                if t["id"] in ids and (
                    t["type"] != "library-songs"
                    or sum(self.matches(t, r) for r in before) != 1
                ):
                    raise ValueError(
                        "含重复录音或非歌曲条目，无法保证只移出一次，未执行"
                    )
            for i in ids:
                if i in skipped:
                    continue
                try:
                    self.submit(
                        "delete",
                        f"{PL}/{pid}/tracks?ids%5Blibrary-songs%5D={i}&mode=all",
                    )
                    for limit, delay in enumerate((0.6, 1.3, 2.5, 4), 86):
                        time.sleep(delay)
                        remaining = self.contents(pid, limit)
                        size = len(remaining)
                        expected = Counter(t["id"] for t in before)
                        expected.subtract(changed + [i])
                        if Counter(t["id"] for t in remaining) == expected:
                            changed.append(i)
                            break
                    else:
                        error = "移出操作未确认，请查看歌单再继续"
                        break
                except RuntimeError as exc:
                    error = str(exc)
                    break
        return {
            "changed": changed,
            "skipped": skipped,
            "unverified": [i for i in ids if i not in changed + skipped],
            "total": size,
            "error": error,
        }
