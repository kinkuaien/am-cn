"""Synthetic Apple Music library. These tests never launch a browser or touch an account."""

import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from cloud import PL, SONGS, Library, RequestError

PID = "p.demo"
DEST = PL + "/" + PID
PATH = DEST + "/tracks"


def recording(cid, source="i"):
    return {
        "type": "songs" if not source else "library-songs",
        "id": f"{source}.{cid}" if source else str(cid),
        "catalog_id": str(cid),
        "name": "曲目 " + str(cid),
        "artist": "歌手",
        "album": "精选",
    }


def playlist(pid=PID, name="歌单", **extras):
    return {
        "id": pid,
        "type": "library-playlists",
        "canEdit": True,
        "name": name,
        **extras,
    }


def page(rows):
    return {"data": rows, "total": len(rows), "next": False}


class Fixture:
    def __init__(self):
        self.rows = {
            PL: [playlist()],
            PATH: [],
            SONGS: [recording(i) for i in range(1, 6)],
        }
        self.writes = []
        self.batches = []
        self.unknown = False
        self.ignore = False

    def read_pages(self, paths):
        self.batches.append(len(paths))
        return [self("get", path) for path in paths]

    def __call__(self, method, url, body=None):
        parts = urlsplit(url)
        path = parts.path
        args = parse_qs(parts.query)
        if method == "get":
            if "ids" in args:
                ids = args["ids"][0].split(",")
                if path == "/v1/catalog/cn/songs":
                    return page([recording(i, "") for i in ids if i != "99"])
                assert path == SONGS
                sources = self.rows[SONGS] + [recording(7, "a")]
                return page([r for r in sources if r["id"] in ids])
            if path in self.rows:
                rows = self.rows[path]
                off = int(args["offset"][0])
                end = off + int(args["limit"][0])
                return {
                    "data": rows[off:end],
                    "total": len(rows),
                    "next": end < len(rows),
                }
            target = [r for r in self.rows[PL] if path == PL + "/" + r["id"]]
            if not target:
                raise RequestError(404)
            return page(target)
        self.writes.append((method, url, body))
        if self.ignore:
            raise RequestError(0)
        if method == "post" and path == PL:
            new = playlist("p.new", body["attributes"]["name"])
            self.rows[PL].append(new)
            result = page([new])
        elif method == "patch" and path == DEST:
            self.rows[PL][0].update(body["attributes"])
            result = {}
        elif method == "post" and path == PATH:
            for r in body["data"]:
                self.rows[PATH].append(recording(r["id"].removeprefix("i.")))
            result = {}
        elif method == "delete" and path == PATH:
            uid = args["ids[library-songs]"][0]
            self.rows[PATH] = [r for r in self.rows[PATH] if r["id"] != uid]
            result = {}
        else:
            raise AssertionError((method, path))
        if self.unknown:
            raise RequestError(0)
        return result


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.api = Fixture()
        self.lib = Library(self.api)
        self.enterContext(patch("cloud.time.sleep"))

    def test_creation_and_rename_checked(self):
        new = self.lib.new_playlist("测试列表")
        self.assertEqual(new["id"], "p.new")
        self.assertIs(self.api.writes[0][2]["attributes"]["isPublic"], False)
        self.assertEqual(self.lib.rename_playlist(PID, "新名称")["name"], "新名称")
        self.assertEqual(len(self.api.writes), 2)

    def test_names_and_rights(self):
        for name in ["", "  ", "\n", "歌 单", "a" * 181]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.lib.new_playlist(name)
        for restricted in [playlist(canEdit=False), playlist(collaboration=True)]:
            self.api.rows[PL] = [restricted]
            self.assertFalse(self.lib.list_playlists()[0]["ordinary"])
            with self.assertRaises(ValueError):
                self.lib.rename_playlist(PID, "测试")
            with self.assertRaises(ValueError):
                self.lib.add_catalog_tracks(PID, ["5"])
        self.assertFalse(self.api.writes)

    def test_lost_acknowledgement_only_reads_back(self):
        self.api.unknown = True
        self.assertEqual(self.lib.new_playlist("新建")["id"], "p.new")
        self.assertEqual(self.lib.rename_playlist(PID, "改名")["name"], "改名")
        self.assertEqual(self.lib.add_catalog_tracks(PID, ["1"])["added_count"], 1)
        self.assertEqual(
            self.lib.edit_playlist(PID, "remove", ["i.1"])["changed"], ["i.1"]
        )
        self.assertEqual(len(self.api.writes), 4)

    def test_unconfirmed_never_resubmits(self):
        self.api.ignore = True
        with self.assertRaisesRegex(RuntimeError, "不要重复"):
            self.lib.new_playlist("无回执")
        out = self.lib.add_catalog_tracks(PID, ["1"])
        self.assertEqual(out["results"][0]["status"], "unverified")
        self.assertEqual(len(self.api.writes), 2)

    def test_catalog_preview_duplicate_existing_and_missing(self):
        self.api.rows[PATH] = [recording(1)]
        out = self.lib.add_catalog_tracks(
            PID, ["1", "2", "https://music.apple.com/cn/song/2", "99"], True
        )
        self.assertEqual(out["duplicate_inputs"], 1)
        self.assertEqual(
            [r["status"] for r in out["results"]], ["skipped", "planned", "failed"]
        )
        self.assertFalse(self.api.writes)

    def test_order_and_repeat(self):
        for expected in ("added", "skipped"):
            result = self.lib.add_catalog_tracks(PID, ["7", "2"])
            self.assertEqual([r["status"] for r in result["results"]], [expected] * 2)
        self.assertEqual([t["id"] for t in self.api.rows[PATH]], ["i.7", "i.2"])
        self.assertEqual(len(self.api.writes), 1)

    def test_empty_relationship_404_is_cross_checked(self):
        api = Mock(side_effect=[RequestError(404), page([recording(2)])])
        self.assertEqual(Library(api).contents(PID)[0]["id"], "i.2")
        api.assert_called_with("get", DEST + "?include=tracks")
        api = Mock(side_effect=[RequestError(404), RequestError(404)])
        with self.assertRaises(RequestError):
            Library(api).contents(PID)

    def test_ambiguous_or_failed_write_is_not_success(self):
        with patch.object(
            self.lib, "contents", return_value=[recording(2), recording(2)]
        ):
            self.assertEqual(self.lib.append(PID, [], [recording(2)])[0], {})
        with patch.object(self.lib, "contents", side_effect=RequestError(429)):
            self.assertEqual(self.lib.append(PID, [], [recording(3)]), ({}, None))
        self.assertEqual(len(self.api.writes), 2)

    def test_permission_denied_surfaces(self):
        self.lib.request = Mock(side_effect=RequestError(403))
        with self.assertRaisesRegex(RequestError, "403"):
            self.lib.submit("post", PATH, {})
        self.lib.request.assert_called_once()

    def test_edit_works_across_library_and_subscription(self):
        self.api.rows[PATH] = [recording(1)]
        result = self.lib.edit_playlist(PID, "add", ["i.1", "a.7", "i.2", "a.7"])
        self.assertEqual(result["changed"], ["a.7", "i.2"])
        self.assertEqual(result["skipped"], ["i.1"])
        self.assertEqual(
            self.api.writes[0][2]["data"],
            [{"id": "7", "type": "songs"}, {"id": "i.2", "type": "library-songs"}],
        )
        self.assertEqual(
            self.lib.edit_playlist(PID, "add", ["a.7"])["skipped"], ["a.7"]
        )
        before = self.api.rows[SONGS].copy()
        result = self.lib.edit_playlist(PID, "remove", ["i.7", "i.3", "i.2"])
        self.assertEqual(result["changed"], ["i.7", "i.2"])
        self.assertEqual(result["skipped"], ["i.3"])
        self.assertEqual(self.api.rows[SONGS], before)

    def test_uncertain_removal_stops_batch(self):
        self.api.rows[PATH] = [recording(1), recording(2)]
        self.api.ignore = True
        out = self.lib.edit_playlist(PID, "remove", ["i.1", "i.2"])
        self.assertEqual(out["unverified"], ["i.1", "i.2"])
        self.assertTrue(out["error"])
        self.assertEqual(len(self.api.writes), 1)

    def test_untrusted_id_and_ambiguous_removal(self):
        self.api.rows[PATH] = [recording(1), {**recording(1), "id": "i.duplicate"}]
        for action, ids in [
            ("remove", ["i.1"]),
            ("remove", ["a.7"]),
            ("add", ["a.no"]),
            ("remove", ["i.1&x=3"]),
            ("add", ["i.2", "i.unknown"]),
            ("add", ["i.1"] * 26),
            ("add", []),
        ]:
            with self.subTest(action=action, ids=ids), self.assertRaises(ValueError):
                self.lib.edit_playlist(PID, action, ids)
        for ids in [[], ["1"] * 6, ["https://music.apple.com/us/song/1"]]:
            with self.assertRaises(ValueError):
                self.lib.add_catalog_tracks(PID, ids)
        with self.assertRaises(ValueError):
            self.lib.contents("p.demo/../other")
        self.assertFalse(self.api.writes)

    def test_subscription_id_confirmation(self):
        with self.assertRaises(ValueError):
            self.lib.append(PID, [], [{**recording(1), "id": "a.2"}])
        self.assertFalse(self.api.writes)

    def test_subscription_search_only_unique_tracks(self):
        self.api.rows[PL].append(
            playlist("p.sub", "订阅", canEdit=False, global_id="other")
        )
        self.api.rows[PL + "/p.sub/tracks"] = [recording(2, "a"), recording(7, "a")]
        out = self.lib.tracks(include_subscriptions=True)
        self.assertEqual(out["total"], 6)
        self.assertEqual(out["items"][-1]["subscription_id"], "p.sub")
        self.assertEqual(self.lib.tracks(query="曲目 7")["total"], 0)
        with self.assertRaises(ValueError):
            self.lib.tracks(playlist_id=PID, include_subscriptions=True)

    def test_pagination_and_bounded_batches(self):
        self.api.rows[SONGS] = [recording(i) for i in range(650)]
        part = self.lib.tracks(limit=195, offset=74)
        self.assertEqual(part["items"][-1]["id"], "i.268")
        self.assertFalse(self.api.batches)
        result = self.lib.tracks(query="歌手 精选", offset=647, limit=10)
        self.assertEqual(
            [r["id"] for r in result["items"]], ["i.647", "i.648", "i.649"]
        )
        self.assertEqual(self.api.batches, [1, 4, 2])
        for args in ({"limit": 201}, {"limit": 0}, {"offset": -1}):
            with self.assertRaises(ValueError):
                self.lib.tracks(**args)

    def test_short_or_changing_pages(self):
        for output in [[], [{"data": [], "total": 1}], [{"data": []}]]:
            with (
                self.subTest(output=output),
                patch.object(self.api, "read_pages", return_value=output),
                self.assertRaises(RuntimeError),
            ):
                self.lib.scan([SONGS])
        api = Mock(
            side_effect=[
                {"data": [recording(1)], "total": 3, "next": True},
                {"data": [recording(2)], "total": 2},
            ]
        )
        with self.assertRaises(RuntimeError):
            Library(api).pages(SONGS)
