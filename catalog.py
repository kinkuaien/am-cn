"""Fetch only the public metadata needed for Chinese storefront songs."""

import json
import re
import subprocess
import sys
import unicodedata
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

ROOT = "https://music.apple.com/cn/"
DIGITS = re.compile(r"[1-9][0-9]{0,18}")


def song_id(value: str) -> str:
    value = value.strip()
    if DIGITS.fullmatch(value):
        return value
    if "\\" in value or any(ord(c) < 32 for c in value):
        raise ValueError("歌曲链接格式无效")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"https", "music"}
        or parsed.netloc.lower() != "music.apple.com"
    ):
        raise ValueError("请提供国区歌曲 ID 或 music.apple.com/cn 的歌曲链接")
    match = re.fullmatch(
        r"/cn/(song|album)/(?:[^/]+/)?([1-9][0-9]{0,18})/?", parsed.path
    )
    if not match:
        raise ValueError("仅接受国区单曲链接或带 i 参数的国区专辑链接")
    ids = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=50).get("i", [])
    if match[1] == "song" and (not ids or ids == [match[2]]):
        return match[2]
    if match[1] == "album" and len(ids) == 1 and DIGITS.fullmatch(ids[0]):
        return ids[0]
    raise ValueError("歌曲编号缺失或有歧义，请使用歌曲分享链接")


def local_proxy():
    raw = subprocess.check_output(["/usr/sbin/scutil", "--proxy"], text=True, timeout=3)
    conf = dict(re.findall(r"^\s*(HTTPS\w+) : (\S+)", raw, re.MULTILINE))
    if (
        conf.get("HTTPSEnable") == "1"
        and conf.get("HTTPSProxy") in {"127.0.0.1", "localhost"}
        and conf.get("HTTPSPort", "").isdigit()
    ):
        return ["--proxy", "http://127.0.0.1:" + conf["HTTPSPort"]]
    return []


class AppleRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(ROOT):
            raise RuntimeError("国区页面跳转到其他站点或地区，已停止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def public_page(path):
    with build_opener(AppleRedirect()).open(ROOT + path, timeout=12) as response:
        data = response.read(12582913)
        if len(data) > 12582912:
            raise RuntimeError("国区页面过大")
        return data.decode("utf-8")


def mac_page(path):
    args = [
        "/usr/bin/curl",
        "-q",
        "--http1.1",
        "-fsSL",
        "--proto",
        "=https",
        "--max-redirs",
        "4",
        "--connect-timeout",
        "5",
        "--max-time",
        "12",
        "--max-filesize",
        "12582912",
        *local_proxy(),
        ROOT + path,
    ]
    return subprocess.check_output(args, text=True, stderr=subprocess.PIPE, timeout=14)


def page(path):
    try:
        html = mac_page(path) if sys.platform == "darwin" else public_page(path)
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        raise RuntimeError(
            "无法获取 Apple Music 国区页面，请检查网络及该歌曲是否在国区上架"
        ) from exc
    marker = 'id="serialized-server-data">'
    try:
        return json.loads(html.split(marker, 1)[1].split("</script>", 1)[0])
    except (IndexError, ValueError) as exc:
        raise RuntimeError(
            "Apple Music 国区网页格式变化或暂时无法访问，未确认歌曲"
        ) from exc


def resolve(cid: str) -> dict:
    if not DIGITS.fullmatch(cid):
        raise ValueError("无效的目录编号")
    data = page("song/" + cid)
    try:
        entry = data["data"][0]
        song = entry["data"]["sections"][0]["items"][0]
        desc = song["contentDescriptor"]
        if (
            entry["intent"]["contentDescriptor"]["locale"]["storefront"] != "cn"
            or desc["kind"] != "song"
            or str(desc["identifiers"]["storeAdamID"]) != cid
            or song_id(desc["url"]) != cid
        ):
            raise ValueError("目录编号或地区不匹配")
        meta = {
            "name": song["title"],
            "artist": song["artists"],
            "album": song["album"],
        }
        if not all(isinstance(v, str) and v.strip() for v in meta.values()):
            raise ValueError("歌曲信息不完整")
        artists = [a.get("title") for a in (song.get("artistLinks") or [])]
        aliases = {meta["artist"]}
        if len(artists) > 1 and all(isinstance(a, str) and a for a in artists):
            # Music's Chinese UI joins the same people with 及, the website uses &.
            for separator in ("及", " & ", "、", ", ", "和", " and "):
                aliases.add(separator.join(artists))
                for mid in ("、", ", "):
                    aliases.add(mid.join(artists[:-1]) + separator + artists[-1])
        return dict(
            catalog_id=cid, url=ROOT + "song/" + cid, _artists=sorted(aliases), **meta
        )
    except (TypeError, IndexError, KeyError, ValueError, AttributeError) as exc:
        raise RuntimeError(f"国区单曲 {cid} 的编号或版本信息未能核实，未添加") from exc


def results(obj):
    if isinstance(obj, dict):
        if obj.get("itemKind") == "songs":
            d = obj.get("contentDescriptor") or {}
            url = d.get("url") or ""
            if url.startswith(ROOT):
                cid = str((d.get("identifiers") or {}).get("storeAdamID", ""))
                try:
                    if song_id(url) == cid:
                        yield {
                            "name": obj.get("title"),
                            "artist": (obj.get("subtitle") or "")
                            .split("·", 1)[-1]
                            .strip(),
                            "catalog_id": cid,
                            "url": url,
                        }
                except ValueError:
                    pass
        else:
            for v in obj.values():
                yield from results(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from results(v)


def search(query):
    if not 1 <= len(query.strip()) <= 160:
        raise ValueError("请提供 1–160 字的搜索词")
    data = page("search?term=" + quote(query.strip(), safe=""))
    return list({s["catalog_id"]: s for s in results(data)}.values())[:25]


def norm(s):
    text = unicodedata.normalize("NFKC", s or "").casefold()
    return "".join(
        c for c in text if not c.isspace() and c not in "\u200b\u200e\u200f\ufeff"
    ).replace("’", "'")


def key(row):
    return tuple(norm(row.get(k)) for k in ("name", "artist", "album"))
