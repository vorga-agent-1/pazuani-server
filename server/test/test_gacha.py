import base64
import copy
import json
import sqlite3
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import app
import character_inventory as inventory
import database
import gacha
import service
import wire_protocol
from . import fixtures


class GachaTests(unittest.TestCase):
    def setUp(self):
        self.db = str(Path.cwd() / (".gacha-test-" + uuid.uuid4().hex + ".sqlite"))
        self.addCleanup(self.cleanup_database)
        fixtures.create_saves(self.db, [("a", 7), ("b", 7), ("empty", 8)])
        inventory.initialize(self.db)
        gacha.initialize(self.db)
        self.starter = {
            "char_id": 7, "serial_no": 0, "lv": 30, "exp": 123,
            "param": {"em_id": 7, "em_name": "既有角色", "model_id": 42,
                      "detail": {"known": [1, 2]}},
            "awake_param": {"level": 9}, "grace": [3], "skill": [4],
            "favorite": True, "equipment": [5], "unknown_instance_state": 6,
        }
        inventory.initialize_starter_inventory(self.db, "a", self.starter)
        inventory.grant(self.db, "b", self.starter)

    def cleanup_database(self):
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(self.db + suffix).unlink(missing_ok=True)

    def test_draw_persists_clean_instances_and_preserves_formation_and_other_user(self):
        formation = inventory.equip_data(self.db, "a")
        other = inventory.stock(self.db, "b")
        result = gacha.draw(self.db, "a", 10)
        self.assertEqual([x["serial_no"] for x in result], list(range(1, 11)))
        for character in result:
            self.assertEqual(character, {
                "char_id": 7, "serial_no": character["serial_no"], "lv": 1, "exp": 0,
                "param": self.starter["param"], "awake_param": {}, "grace": [], "skill": [],
                "new_flag": True,
            })
        self.assertEqual(inventory.stock(self.db, "a")["stock_array"], [self.starter] + result)
        self.assertEqual(inventory.stock(self.db, "b"), other)
        self.assertEqual(inventory.equip_data(self.db, "a"), formation)
        result[0]["param"]["detail"]["known"].append(99)
        self.assertEqual(result[1]["param"], self.starter["param"])
        self.assertEqual(inventory.stock(self.db, "a")["stock_array"][1]["param"],
                         self.starter["param"])

    def test_concurrent_draws_allocate_unique_serials(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: gacha.draw(self.db, "a", 10), range(12)))
        serials = [character["serial_no"] for batch in results for character in batch]
        self.assertEqual(sorted(serials), list(range(1, 121)))
        self.assertEqual(inventory.count(self.db, "a"), {"num": 121})
        self.assertEqual(inventory.stock(self.db, "b")["stock_array"], [self.starter])

    def test_request_id_retries_are_atomic_and_user_scoped(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(
                lambda _: gacha.draw(self.db, "a", 10, "request-1"), range(12)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(inventory.count(self.db, "a"), {"num": 11})
        self.assertEqual(gacha.draw(self.db, "a", 10, "request-1"), results[0])
        with self.assertRaises(gacha.RequestConflict):
            gacha.draw(self.db, "a", 1, "request-1")
        self.assertEqual(gacha.draw(self.db, "b", 1, "request-1")[0]["serial_no"], 1)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 11})

    def test_unidentified_draws_are_recorded_but_not_deduplicated(self):
        record = database.GachaTransaction.record_draw
        with patch.object(database.GachaTransaction, "record_draw", autospec=True, side_effect=record) as recorded:
            first = gacha.draw(self.db, "a", 1)
            second = gacha.draw(self.db, "a", 1)
        self.assertNotEqual(first, second)
        self.assertEqual([call.args[2] for call in recorded.call_args_list], [None, None])

    def test_signed_handler_retries_without_opening_a_listener(self):
        database.initialize_saves(self.db)
        database.mark_tutorial_complete(self.db, "a")
        config = (b"cipher", b"signature", 63000)
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.db, original_config=config,
                                   character_inventory_enabled=True, character_placeholder_defaults=True),
            path=service.FRIEND_GACHA_PATH, signed_protocol_available=lambda: True,
            prepare_starter_inventory=lambda *_: True, respond=Mock(), original_response=Mock())
        payload = {"user_id": "a", "session_id": "local", "device_id": "device",
                   "gacha_id": 1, "use_item": 0, "num": 1, "app_time": -1,
                   "local_request_id": "draw-1"}

        def request(data):
            plain = json.dumps(data, separators=(",", ":"))
            encrypted = base64.b64encode(wire_protocol.transform(plain.encode(), config[0])).decode()
            body = urlencode({"data": encrypted, "signature": wire_protocol.sign(plain, config[1])}).encode()
            handler.request_body = body
            handler.headers = Message()
            handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
            handler.headers["Content-Length"] = str(len(body))
            app.AccountHandler.signed_protocol_post(handler)

        with self.assertLogs(level="WARNING"):
            request(payload)
            first = handler.original_response.call_args.args[0]
            request(payload)
            self.assertEqual(handler.original_response.call_args.args[0], first)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 2})
        request({**payload, "num": 10})
        handler.respond.assert_called_with(409, {"error": "local request id conflict"})
        request({**payload, "local_request_id": None})
        handler.respond.assert_called_with(400, {"error": "invalid request"})

    def test_bad_arguments_missing_save_and_missing_starter_fail(self):
        for count in (0, 2, -1, 11, True, 1.0, "1", None, 2 ** 31):
            with self.subTest(count=count), self.assertRaises(ValueError):
                gacha.draw(self.db, "a", count)
        for user_id in (None, "", 1, "x" * 257):
            with self.subTest(user_id=user_id), self.assertRaises(ValueError):
                gacha.draw(self.db, user_id, 1)
        for request_id in ("", "bad id", "x" * 129, 1, True):
            with self.subTest(request_id=request_id), self.assertRaises(ValueError):
                gacha.draw(self.db, "a", 1, request_id)
        with self.assertRaises(LookupError):
            gacha.draw(self.db, "missing", 1)
        with self.assertRaises(LookupError):
            gacha.draw(self.db, "empty", 1)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})

    def test_serial_limit_capacity_and_gaps(self):
        high = copy.deepcopy(self.starter)
        high["serial_no"] = inventory.MAX_INT - 1
        inventory.grant(self.db, "a", high)
        result = gacha.draw(self.db, "a", 1)
        self.assertEqual(result[0]["serial_no"], inventory.MAX_INT)
        before = inventory.stock(self.db, "a")
        with self.assertRaises(OverflowError):
            gacha.draw(self.db, "a", 1)
        self.assertEqual(inventory.stock(self.db, "a"), before)
        with patch.object(gacha, "MAX_INVENTORY", 2):
            with self.assertRaises(OverflowError):
                gacha.draw(self.db, "b", 10)
            self.assertEqual(gacha.draw(self.db, "b", 1)[0]["serial_no"], 1)
            with self.assertRaises(OverflowError):
                gacha.draw(self.db, "b", 1)

    def test_ten_draw_serial_boundary_is_atomic(self):
        high = copy.deepcopy(self.starter)
        high["serial_no"] = inventory.MAX_INT - 10
        inventory.grant(self.db, "a", high)
        result = gacha.draw(self.db, "a", 10)
        self.assertEqual([x["serial_no"] for x in result],
                         list(range(inventory.MAX_INT - 9, inventory.MAX_INT + 1)))
        high["serial_no"] = inventory.MAX_INT - 9
        inventory.grant(self.db, "b", high)
        before = inventory.stock(self.db, "b")
        with self.assertRaises(OverflowError):
            gacha.draw(self.db, "b", 10)
        self.assertEqual(inventory.stock(self.db, "b"), before)

    def test_insert_failure_rolls_back_whole_batch(self):
        before = inventory.stock(self.db, "a")
        formation = inventory.equip_data(self.db, "a")
        add_character = database.GachaTransaction.add_character

        def fail_fifth(transaction, user_id, character_id, serial_no, data):
            if serial_no == 5:
                raise sqlite3.IntegrityError("rejected")
            return add_character(transaction, user_id, character_id, serial_no, data)

        with patch.object(database.GachaTransaction, "add_character", fail_fifth):
            with self.assertRaises(sqlite3.IntegrityError):
                gacha.draw(self.db, "a", 10)
        self.assertEqual(inventory.stock(self.db, "a"), before)
        self.assertEqual(inventory.equip_data(self.db, "a"), formation)
        self.assertEqual(inventory.stock(self.db, "b")["stock_array"], [self.starter])

    def test_request_record_failure_rolls_back_inventory(self):
        with patch.object(database.GachaTransaction, "record_draw",
                          side_effect=sqlite3.IntegrityError("rejected")):
            with self.assertRaises(sqlite3.IntegrityError):
                gacha.draw(self.db, "a", 10, "request-1")
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})

    def test_invalid_starter_data_does_not_create_results(self):
        invalid = copy.deepcopy(self.starter)
        invalid["serial_no"] = 1
        with patch.object(database.GachaTransaction, "first_owned_character",
                          return_value=(0, json.dumps(invalid))):
            with self.assertRaises(ValueError):
                gacha.draw(self.db, "a", 10)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})


if __name__ == "__main__":
    unittest.main()
