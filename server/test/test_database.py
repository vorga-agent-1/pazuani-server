import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import database
import accounts
import character_inventory
import device_identity
import evolution_inventory
import gacha
import game_state
import mail
import preferences
import recovery
import restaurant
import story_gifts
import wallet
from . import fixtures


class DatabaseTest(unittest.TestCase):
    def test_tutorial_state_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            database.initialize_saves(path)
            database.create_save(path, "1", 42)
            database.initialize_saves(path)
            self.assertEqual(database.tutorial_progress(path, "1"), 0)
            self.assertTrue(database.update_tutorial_progress(path, "1", 3))
            self.assertFalse(database.update_tutorial_progress(path, "1", 2))
            self.assertEqual(database.tutorial_progress(path, "1"), 3)
            self.assertTrue(database.update_tutorial_topics(path, "1", 1))
            self.assertTrue(database.update_tutorial_topics(path, "1", 4))
            self.assertEqual(database.tutorial_topics(path, "1"), 5)
            self.assertTrue(database.update_tutorial_progress(path, "1", 9))
            self.assertTrue(database.is_tutorial_complete(path, "1"))
            self.assertFalse(database.tutorial_pending(path, "1"))
            self.assertEqual(database.tutorial_progress(path, "1"), 9)
            self.assertTrue(database.mark_tutorial_complete(path, "1"))
            self.assertFalse(database.update_tutorial_progress(path, "1", 8))
            self.assertFalse(database.update_tutorial_progress(path, "missing", 9))
            self.assertFalse(database.update_tutorial_topics(path, "missing", 1))

    def test_missing_save_is_rejected_and_uncommitted_writes_roll_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            database.initialize_saves(path)
            preferences.initialize(path)
            wallet.initialize(path)
            with self.assertRaises(sqlite3.IntegrityError):
                preferences.set_picture(path, "missing", 1)
            database.create_save(path, "1", 42)
            with self.assertRaises(RuntimeError):
                with database.inventory_transaction(path, write=True) as transaction:
                    transaction.create_wallet("1", 7, 9)
                    raise RuntimeError("interrupt transaction")
            with database.inventory_transaction(path) as transaction:
                self.assertIsNone(transaction.wallet_balance("1"))

    def test_save_identifiers_are_bound_as_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            special_user = "player' OR 1=1 --"
            fixtures.create_saves(path, [(special_user, 1), ("other", 2)])
            database.put_item(path, special_user, 4, 3, 0, "", "", 0, 0)
            self.assertEqual(len(database.items(path, special_user)), 1)
            self.assertEqual(database.items(path, "other"), [])
            self.assertTrue(database.delete_save(path, special_user))
            self.assertTrue(database.save_exists(path, "other"))

    def test_schema_has_no_foreign_keys_and_delete_cleans_player_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            accounts.initialize_db(path)
            device_identity.initialize_db(path)
            game_state.initialize_db(path)
            fixtures.create_saves(path, [("a", 1), ("b", 2)])
            for module in (character_inventory, evolution_inventory, gacha, mail, preferences,
                           recovery, restaurant, story_gifts, wallet):
                module.initialize(path)
            schema = Path(database.__file__).with_name("statements.sql").read_text(encoding="utf-8")
            self.assertNotRegex(schema, r"(?i)\b(?:references\s+\w+|foreign\s+key)\b")
            fixtures.insert_wallet(path, "a", 8, 2)
            fixtures.insert_wallet(path, "b", 3, 1)
            preferences.set_picture(path, "a", 1)
            mail.deliver(path, "a", "m", "subject", "body", "date", False, money=1)
            database.put_item(path, "a", 5, 2, 0, "", "", 0, 0)
            restaurant.home(path, "a", False)
            self.assertTrue(database.delete_save(path, "a"))
            self.assertFalse(database.delete_save(path, "a"))
            self.assertIsNone(wallet.balance(path, "a"))
            self.assertIsNone(mail.count(path, "a"))
            self.assertIsNone(preferences.get(path, "a"))
            self.assertEqual(wallet.balance(path, "b"), {"money": 3, "anitama": 1})
            database.create_save(path, "a", 1)
            self.assertEqual(wallet.balance(path, "a"), {"money": 0, "anitama": 0})
            self.assertEqual(mail.count(path, "a"), {"notOpenNum": 0})
            self.assertEqual(database.items(path, "a"), [])
            self.assertEqual(restaurant.home(path, "a", False)["manpuku_rate"], 0)
