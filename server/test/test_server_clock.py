import hashlib
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import accounts
import server_clock


class ServerClockTests(unittest.TestCase):
    def test_calendar_format_converts_timezone_and_rejects_naive_values(self):
        instant = datetime(2026, 12, 15, 11, 30, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(server_clock.format_utc(instant, "%Y-%m-%d %H:%M:%S"), "2026-12-15 03:30:00")
        with self.assertRaises(ValueError):
            server_clock.format_utc(instant.replace(tzinfo=None), "%Y-%m-%d")

    def test_session_expiration_uses_unix_seconds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "clock.sqlite")
            accounts.initialize_db(path)
            accounts.register(path, "user", "password")
            with mock.patch.object(server_clock, "unix_seconds", side_effect=[100, 101]):
                session = accounts.authenticate(path, "user", "password")
            token_hash = hashlib.sha256(session["token"].encode("ascii")).digest()
            with mock.patch.object(server_clock, "unix_seconds", return_value=101 + accounts.SESSION_SECONDS - 1):
                self.assertIsNotNone(accounts.find_session(path, token_hash))
            with mock.patch.object(server_clock, "unix_seconds", return_value=101 + accounts.SESSION_SECONDS):
                self.assertIsNone(accounts.find_session(path, token_hash))
