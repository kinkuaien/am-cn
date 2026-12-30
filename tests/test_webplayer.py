"""Exercise the browser boundary without depending on a locally installed browser."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import catalog
import webplayer
from cloud import RequestError
from webplayer import MusicKit, require_cn


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.api = MusicKit(None)
        self.send = self.enterContext(patch.object(self.api, "send"))

    def test_rejects_external_or_destructive_paths(self):
        for method, path in (
            ("get", "https://example.org"),
            ("get", "/v1/catalog/us/songs?ids=1"),
            ("get", "/v1/me/library/playlists/p.test/../other"),
            ("delete", "/v1/me/library/playlists/p.test"),
            ("delete", "/v1/me/library/songs/i.1"),
            ("post", "/v1/me/library/songs"),
            ("patch", "/v1/me/storefront"),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.api(method, path)
        self.send.assert_not_called()

    def test_single_removal_and_empty_response(self):
        path = (
            "/v1/me/library/playlists/p.test/tracks?ids%5Blibrary-songs%5D=i.1&mode=all"
        )
        self.send.return_value = [{"status": 204, "data": None}]
        self.assertEqual(self.api("delete", path)["status"], 204)
        self.send.assert_called_once_with(
            [{"method": "delete", "path": path, "body": None}]
        )

    def test_invalid_response_and_http_errors(self):
        for response in (
            None,
            {},
            {"status": 200},
            {"status": 401},
            {"status": 429},
            {"status": "invalid"},
        ):
            self.send.return_value = [response]
            with self.subTest(response=response), self.assertRaises(RequestError):
                self.api("get", "/v1/me/storefront")

    def test_region_must_be_explicit(self):
        for regions in [[], [{"id": "us"}], [{"id": "cn"}, {"id": "us"}]]:
            with self.assertRaisesRegex(RuntimeError, "中国大陆"):
                require_cn(Mock(return_value={"data": regions}))
        require_cn(Mock(return_value={"data": [{"id": "cn"}]}))

    def test_batches_limited_to_four_reads(self):
        path = "/v1/me/library/songs?limit=100&offset=0"
        for paths in [[], [path] * 5, [path, "/bad"]]:
            with self.assertRaises(ValueError):
                self.api.read_pages(paths)
        self.send.assert_not_called()
        self.send.return_value = [{"data": [], "status": 200}] * 4
        self.assertEqual(len(self.api.read_pages([path] * 4)), 4)
        self.send.assert_called_once_with([{"method": "get", "path": path}] * 4)

    def test_public_redirect_must_keep_region(self):
        for url in [
            "https://music.apple.com/us/song/1",
            "https://music.apple.com.example.org/cn/song/1",
        ]:
            with self.assertRaises(RuntimeError):
                catalog.AppleRedirect().redirect_request(None, None, 302, "", {}, url)


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"AM_CN_BROWSER": "chrome"}))
        self.enterContext(patch.object(webplayer, "storage", return_value=self.root))
        driver = MagicMock()
        driver.Error = type("BrowserError", (Exception,), {})
        driver.TimeoutError = type("WaitError", (driver.Error,), {})
        self.enterContext(patch.dict(sys.modules, {"playwright.sync_api": driver}))
        runner = driver.sync_playwright.return_value.__enter__.return_value
        self.launch = runner.chromium.launch_persistent_context
        self.ctx = self.launch.return_value
        self.page = MagicMock()
        self.ctx.pages = [self.page]

    def test_unlogged_does_not_launch(self):
        with self.assertRaisesRegex(RuntimeError, "login.cmd"), webplayer.session():
            self.fail()
        self.launch.assert_not_called()

    def test_dedicated_profile_and_close(self):
        self.page.evaluate.return_value = [{"status": 200, "data": [{"id": "cn"}]}]
        with webplayer.session(interactive=True):
            call = self.launch.call_args
            self.assertEqual(call.args[0], str(self.root / "browser-chrome"))
            self.assertFalse(call.kwargs["headless"])
            self.assertTrue(call.kwargs["chromium_sandbox"])
            self.page.route.assert_called_once()
        self.ctx.close.assert_called_once()

    def test_wrong_region_closes_and_fails_before_edit(self):
        self.page.evaluate.return_value = [{"status": 200, "data": [{"id": "us"}]}]
        with (
            self.assertRaisesRegex(RuntimeError, "中国大陆"),
            webplayer.session(interactive=True),
        ):
            self.fail()
        self.ctx.close.assert_called_once()
        self.page.evaluate.assert_called_once()

    def test_invalid_browser_rejected(self):
        with (
            patch.dict(os.environ, {"AM_CN_BROWSER": "other"}),
            self.assertRaises(RuntimeError),
        ):
            webplayer.channel()
