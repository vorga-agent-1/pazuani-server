import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from unittest import mock

import recovery
import database


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "game.sqlite")
        database.initialize_saves(self.db)
        recovery.initialize(self.db)
        self.rules = recovery.Rules(3, 10, 2, 20)
        database.create_save(self.db, "a", 123)
        database.mark_tutorial_complete(self.db, "a")

    def test_existing_tutorial_bp_is_migrated_without_inventing_elapsed_time(self):
        database.create_save(self.db, "consumed", 123)
        self.assertTrue(database.consume_tutorial_bp(self.db, "consumed"))
        database.mark_tutorial_complete(self.db, "consumed")
        state = recovery.update(self.db, "consumed", self.rules, now=100)
        self.assertEqual((state["stamina"], state["bp"], state["bp_next"], state["bp_full"]),
                         (3, 0, 20, 40))
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=119)["bp"], 0)
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=120)["bp"], 1)
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=140)["bp"], 2)

    def test_consumption_recovers_on_intervals_and_caps_across_connections(self):
        state = recovery.update(self.db, "a", self.rules, resource="stamina", amount=2, now=100)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (1, 10, 20))
        state = recovery.update(self.db, "a", self.rules, now=115)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (2, 5, 5))
        state = recovery.update(self.db, "a", self.rules, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"]), (3, 0))
        state = recovery.update(self.db, "a", self.rules, resource="stamina", amount=1, now=201)
        self.assertEqual((state["stamina"], state["stamina_next"]), (2, 10))

    def test_insufficient_resource_and_rule_change_do_not_mutate_state(self):
        recovery.update(self.db, "a", self.rules, resource="stamina", amount=3, now=100)
        with self.assertRaises(LookupError):
            recovery.update(self.db, "a", self.rules, resource="stamina", amount=2, now=110)
        with self.assertRaises(recovery.RecoveryConflict):
            recovery.update(self.db, "a", recovery.Rules(4, 10, 2, 20), now=110)
        with self.assertRaises(recovery.RecoveryConflict):
            recovery.update(self.db, "a", self.rules, now=99)
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=110)["stamina"], 1)

    def test_tutorial_and_missing_saves_are_not_initialized(self):
        database.create_save(self.db, "pending", 123)
        self.assertIsNone(recovery.update(self.db, "pending", self.rules, now=100))
        self.assertIsNone(recovery.update(self.db, "missing", self.rules, now=100))
        with database.recovery_transaction(self.db) as transaction:
            self.assertIsNone(transaction.read("pending"))
            self.assertIsNone(transaction.read("missing"))

    def test_concurrent_consumption_is_atomic(self):
        def spend(_):
            try:
                recovery.update(self.db, "a", self.rules, resource="stamina", amount=1, now=100)
                return True
            except LookupError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(spend, range(8)))
        self.assertEqual(sum(results), 3)
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=100)["stamina"], 0)

    def test_clock_is_read_after_acquiring_the_write_lock(self):
        acquiring = Event()
        transaction = database.recovery_transaction

        @contextmanager
        def observed_transaction(path):
            acquiring.set()
            with transaction(path) as locked:
                yield locked

        with (ThreadPoolExecutor(max_workers=1) as pool,
              mock.patch.object(database, "recovery_transaction", side_effect=observed_transaction),
              mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100) as clock):
            with transaction(self.db):
                result = pool.submit(recovery.update, self.db, "a", self.rules)
                self.assertTrue(acquiring.wait(5))
                clock.assert_not_called()
            self.assertEqual(result.result(timeout=5)["stamina"], 3)
            clock.assert_called_once_with()

    def test_rules_require_all_values_and_client_range(self):
        self.assertIsNone(recovery.load_rules({}))
        names = ("PAZUANI_TEST_STAMINA_MAX", "PAZUANI_TEST_STAMINA_INTERVAL",
                 "PAZUANI_TEST_BP_MAX", "PAZUANI_TEST_BP_INTERVAL")
        env = dict(zip(names, ("3", "10", "2", "20")))
        self.assertEqual(recovery.load_rules(env), self.rules)
        for invalid in ({names[0]: "1"}, {**env, names[0]: "-1"},
                        {**env, names[1]: "2147483647"}, {**env, names[1]: "3599"}):
            with self.assertRaises(ValueError):
                recovery.load_rules(invalid)


if __name__ == "__main__":
    unittest.main()
