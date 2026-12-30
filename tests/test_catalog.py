"""Offline checks. No network traffic or live Music operations."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import catalog
import online
import server

PID = "ABCDEF0000000000"
NAME = "测试"
ROW = {"name": "歌名", "album": "专辑", "artist": "甲 & 乙", "id": "1234567887654321"}
PL = {"id": PID, "name": NAME, "ordinary": True}


def fake_resolve(cid):
    return {
        "name": ROW["name"],
        "album": ROW["album"],
        "artist": ROW["artist"],
        "catalog_id": cid,
    }


def reader(key=""):
    return [] if key else [PL]


class Lookup(unittest.TestCase):
    def test_numeric_and_links(self):
        for value in [
            "12345",
            " https://music.apple.com/cn/song/12345 ",
            "music://music.apple.com/cn/song/name/12345?l=zh",
            "https://music.apple.com/cn/album/a/123?i=12345&ls=1",
        ]:
            self.assertEqual(catalog.song_id(value), "12345")

    def test_bad_region_host_and_ambiguity(self):
        for value in [
            "0",
            "１２３",
            "123.4",
            "-15",
            "1;ls",
            "http://music.apple.com/cn/song/1",
            "https://music.apple.com/cn/album/12",
            "https://music.apple.com/us/song/x/2",
            "https://music.apple.com/cn/album/52?i=5&i=6",
            "https://music.apple.com/cn/song/2?i=8",
            "https://music.apple.com.example/cn/song/2",
            "https://music.apple.com@example.org/cn/song/2",
            "file:///cn/album/12?i=123",
            "https://music.apple.com/cn/playlist/list/1",
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                catalog.song_id(value)

    def test_wrong_version_fails_closed(self):
        d = {
            "intent": {"contentDescriptor": {"locale": {"storefront": "cn"}}},
            "data": {
                "sections": [
                    {
                        "items": [
                            {
                                "title": "歌名",
                                "artists": "甲 & 乙",
                                "album": "专辑",
                                "artistLinks": [{"title": "甲"}, {"title": "乙"}],
                                "contentDescriptor": {
                                    "kind": "song",
                                    "identifiers": {"storeAdamID": "2"},
                                    "url": "https://music.apple.com/cn/song/2",
                                },
                            }
                        ]
                    }
                ]
            },
        }
        with patch.object(catalog, "page", return_value={"data": [d]}):
            with self.assertRaises(RuntimeError):
                catalog.resolve("1")
            song = catalog.resolve("2")
            self.assertIn("甲及乙", song["_artists"])
            self.assertEqual(
                online.find([dict(ROW, artist="甲及乙")], song)[0]["id"], ROW["id"]
            )
            self.assertEqual(online.find([dict(ROW, album="其他专辑")], song), [])
            self.assertEqual(online.find([dict(ROW, name="歌名 (Live)")], song), [])

    def test_invalid_batch_has_no_effect(self):
        for values in [[], ["1"] * 6, ["1", "nope"]]:
            with self.assertRaises(ValueError):
                online.add(lambda *a: self.fail(), PID, values, False)

    def test_ambiguous_destination(self):
        for rows in [[PL, dict(PL, id="B")], [dict(PL, ordinary=False)], []]:
            with self.assertRaises(ValueError):
                online.destination_name(lambda rows=rows: rows, PID)

    def test_writes_are_serialized(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        if sys.platform == "win32":
            self.enterContext(patch.object(server, "storage", return_value=root))
        else:
            target = root / "test.lock"
            target.touch()
            self.enterContext(patch.object(server, "__file__", str(target)))
        with server.writing(), self.assertRaises(RuntimeError), server.writing():
            self.fail()
        with server.writing():
            pass


@patch.object(online, "resolve", side_effect=fake_resolve)
@patch.object(online, "menu", return_value=("ready", ""))
class Edits(unittest.TestCase):
    def test_preview(self, menu, _):
        result = online.add(
            reader, PID, ["2", "https://music.apple.com/cn/song/2"], True
        )
        self.assertEqual(result["duplicate_inputs"], 1)
        self.assertEqual(result["results"][0]["status"], "planned")
        menu.assert_called_once_with()

    def test_duplicate(self, menu, _):
        result = online.add(
            lambda k="": [ROW] if k == PID else reader(k), PID, ["2"], False
        )
        self.assertEqual(result["results"][0]["status"], "skipped")
        menu.assert_called_once_with()

    def test_no_permission(self, menu, _):
        menu.return_value = ("blocked", "no permission")
        result = online.add(reader, PID, ["2"], False)
        self.assertEqual(result["results"][0]["status"], "blocked")
        menu.assert_called_once_with()

    def test_renamed_target(self, menu, _):
        plist = iter([[PL], [dict(PL, name="改名")]])
        result = online.add(
            lambda k="": next(plist) if not k else [], PID, ["1"], False
        )
        self.assertEqual(result["results"][0]["status"], "failed")
        menu.assert_called_once_with()

    def test_failed_readback_stops_batch(self, menu, _):
        menu.side_effect = [("ready", ""), ("submitted", "0")]
        with patch.object(online, "verify", return_value=None):
            result = online.add(reader, PID, ["1", "2"], False)
        self.assertEqual(
            [r["status"] for r in result["results"]], ["unverified", "not_attempted"]
        )
        self.assertEqual(menu.call_count, 2)

    def test_success_and_auto_library(self, menu, _):
        rows = []

        def perform(*args):
            if args:
                rows.append(ROW)
                return "submitted", "0"
            return "ready", ""

        menu.side_effect = perform
        with patch.object(online.time, "sleep"):
            result = online.add(lambda k="": rows if k else [PL], PID, ["2"], False)
        self.assertEqual(result["added_count"], 1)
        self.assertTrue(result["results"][0]["new_in_library"])

    def test_rollback(self, menu, _):
        changes = iter([[ROW], []])
        with patch.object(online.time, "sleep"):
            self.assertIsNone(online.verify(lambda k: next(changes), PID, ROW, set()))
        menu.assert_not_called()


if __name__ == "__main__":
    unittest.main()
