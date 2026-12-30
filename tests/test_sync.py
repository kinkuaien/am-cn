import unittest
from unittest.mock import patch

import server


class SyncTests(unittest.TestCase):
    @patch("server.time.sleep")
    def test_recovers(self, sleep):
        with patch("server._read_once", side_effect=[RuntimeError("列表已变化，请重试"), []]) as read:
            self.assertEqual(server.read("library"), [])
            self.assertEqual(read.call_count, 2)
            sleep.assert_called_once_with(0.25)

    def test_permissions_not_retried(self):
        with patch("server._read_once", side_effect=RuntimeError("permission")) as read:
            with self.assertRaises(RuntimeError):
                server.read()
            read.assert_called_once()

    @patch("server.time.sleep")
    def test_bounded(self, sleep):
        with patch("server._read_once", side_effect=RuntimeError("列表已变化，请重试")) as read:
            with self.assertRaises(RuntimeError):
                server.read()
            self.assertEqual(read.call_count, 3)
