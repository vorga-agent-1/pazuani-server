import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest import mock

import database
import restaurant
import wallet
from . import fixtures


class RestaurantTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = os.path.join(directory.name, "restaurant.sqlite")
        self.now = datetime(2026, 12, 13, 15, 59, 58, tzinfo=timezone.utc)
        fixtures.create_saves(self.db, [("a", 1), ("b", 2)])
        wallet.initialize(self.db)
        restaurant.initialize(self.db)
        self.catalog = {
            1: {"name": "角色一", "model_id": 7},
            2: {"name": "角色二", "model_id": 8},
        }

    def state(self, user_id):
        with database.restaurant_transaction(self.db) as transaction:
            return transaction.state(user_id)

    def set_fullness(self, user_id, rate):
        with database.restaurant_transaction(self.db, write=True) as transaction:
            transaction.update_restaurant_fullness(user_id, rate)

    def test_home_has_exact_wire_fields_and_parseable_utc_date(self):
        local_time = self.now.astimezone(timezone(timedelta(hours=8)))
        result = restaurant.home(self.db, "a", False, now=local_time)
        self.assertEqual(result, {
            "is_reduce_gauge": False, "is_count_down": False, "is_event": False,
            "reduce_gauge_rate": 0.0, "manpuku_rate": 0.0,
            "server_date": "2026-12-13 15:59:58",
        })
        self.assertEqual(datetime.strptime(result["server_date"], "%Y-%m-%d %H:%M:%S"),
                         self.now.replace(tzinfo=None))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(self.state("a"), (0, result["server_date"], None, 0))
        self.assertIsNone(self.state("b"))

    def test_home_preserves_persistent_fullness_and_countdown_is_not_a_grant(self):
        restaurant.home(self.db, "a", False, now=self.now)
        self.set_fullness("a", 0.75)
        tomorrow = self.now + timedelta(days=1)
        result = restaurant.home(self.db, "a", True, now=tomorrow)
        self.assertEqual(result["manpuku_rate"], 0.75)
        self.assertFalse(result["is_reduce_gauge"])
        self.assertFalse(result["is_count_down"])
        self.assertEqual(self.state("a"), (0.75, "2026-12-14 15:59:58", None, 1))
        restaurant.home(self.db, "a", False, now=tomorrow)
        self.assertEqual(self.state("a")[0], 0.75)
        self.assertEqual(self.state("a")[3], 0)

    def test_exit_persists_without_changing_fullness_or_home_state(self):
        restaurant.home(self.db, "a", True, now=self.now)
        self.set_fullness("a", 0.5)
        later = self.now + timedelta(seconds=1)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
        self.assertEqual(self.state("a"), (
            0.5, "2026-12-13 15:59:58", "2026-12-13 15:59:59", 1,
        ))
        self.assertEqual(restaurant.exit_restaurant(self.db, "b", now=later), {})
        self.assertEqual(self.state("b"), (0, None, "2026-12-13 15:59:59", 0))

    def test_missing_save_and_bad_input_do_not_create_state(self):
        self.assertIsNone(restaurant.home(self.db, "missing", False, now=self.now))
        self.assertIsNone(restaurant.exit_restaurant(self.db, "missing", now=self.now))
        self.assertIsNone(self.state("missing"))
        for flag in (0, 1, "false", None, [], {}):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                restaurant.home(self.db, "a", flag, now=self.now)
        for now in (self.now.replace(tzinfo=None), "2026-12-13", 1):
            with self.subTest(now=now), self.assertRaises(ValueError):
                restaurant.home(self.db, "a", False, now=now)
            with self.subTest(now=now), self.assertRaises(ValueError):
                restaurant.exit_restaurant(self.db, "a", now=now)
        self.assertIsNone(self.state("a"))

    def test_atomic_failure_and_concurrent_first_visits(self):
        with mock.patch.object(database.RestaurantTransaction, "record_restaurant_home",
                               side_effect=sqlite3.IntegrityError("rejected")):
            with self.assertRaises(sqlite3.IntegrityError):
                restaurant.home(self.db, "a", False, now=self.now)
        self.assertIsNone(self.state("a"))
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(
                lambda _: restaurant.home(self.db, "a", True, now=self.now), range(8)
            ))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(self.state("a"), (0, "2026-12-13 15:59:58", None, 1))

    def test_initialization_is_repeatable_and_deletion_clears_state(self):
        restaurant.home(self.db, "a", False, now=self.now)
        restaurant.initialize(self.db)
        for rate in (-0.01, 1.01, "bad"):
            with self.subTest(rate=rate), self.assertRaises(sqlite3.IntegrityError):
                self.set_fullness("a", rate)
        self.assertTrue(database.delete_save(self.db, "a"))
        self.assertIsNone(self.state("a"))

    def seed_food(self, *, money=0, anitama=0, num=2):
        fixtures.insert_wallet(self.db, "a", money, anitama)
        fixtures.insert_wallet(self.db, "b", 999, 10)
        for user_id in ("a", "b"):
            for item_id in range(51, 55):
                database.put_item(self.db, user_id, item_id, num, 0, "", "", 0, 0)

    def resources(self, user_id="a"):
        with database.inventory_transaction(self.db) as transaction:
            balance = transaction.wallet_balance(user_id)
        return balance, [(row[0], row[1]) for row in database.items(self.db, user_id)]

    def test_detail_requires_explicit_test_rules_and_character_catalog(self):
        with self.assertRaises(LookupError):
            restaurant.details(self.db, "a", self.catalog)
        with self.assertRaises(LookupError):
            restaurant.give(self.db, "a", 0)
        for catalog in (None, {}):
            with self.subTest(catalog=catalog), self.assertRaises(LookupError):
                restaurant.details(self.db, "a", catalog, allow_sample_defaults=True)
        for character in ({"name": "", "model_id": 1}, {"name": "x", "model_id": True}):
            with self.subTest(character=character), self.assertRaises(ValueError):
                restaurant.details(self.db, "a", {1: character}, allow_sample_defaults=True)
        result = restaurant.details(self.db, "a", self.catalog, allow_sample_defaults=True)
        self.assertEqual(result, {
            "manpuku_rate": 0.0, "model_id": 7, "chara_name": "角色一",
            "gauge_red_white_limit": 100, "gauge_red_limit": 80,
            "gauge_orange_limit": 60, "gauge_yellow_limit": 40,
            "gauge_white_limit": 20, "gauge_black_limit": 0,
            "odango_price": 100, "is_reward_get": False, "is_reduce_gauge": False,
            "reduce_gauge_rate": 0.0, "reward": None,
            "add_param": {"hp_max": 0, "attack_max": 0, "recovery_max": 0},
        })
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertIsNone(self.state("a"))
        self.assertIsNone(restaurant.details(
            self.db, "missing", self.catalog, allow_sample_defaults=True,
        ))
        self.assertIsNone(restaurant.give(
            self.db, "missing", 0, allow_sample_defaults=True,
        ))

    def test_odango_and_all_food_types_debit_exact_shared_resources(self):
        self.seed_food(money=100)
        other = self.resources("b")
        result = restaurant.give(self.db, "a", 0, allow_sample_defaults=True)
        self.assertEqual(result, {"manpuku_rate": 0.1, "osyokujiType": 0, "reward": None})
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertEqual(self.resources()[1], [(51, 2), (52, 2), (53, 2), (54, 2)])
        for meal, gain in ((1, 0.2), (2, 0.3), (3, 0.4), (4, 0.5)):
            with self.subTest(meal=meal):
                self.set_fullness("a", 0)
                result = restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
                self.assertEqual(result, {
                    "manpuku_rate": gain, "osyokujiType": meal, "reward": None,
                })
                self.assertEqual(dict(self.resources()[1])[50 + meal], 1)
                self.assertEqual(restaurant.details(
                    self.db, "a", self.catalog, allow_sample_defaults=True,
                )["manpuku_rate"], gain)
                self.assertEqual(restaurant.home(
                    self.db, "a", False, now=self.now,
                )["manpuku_rate"], gain)
        self.assertEqual(self.resources("b"), other)

    def test_fullness_cap_preserves_visit_fields_and_has_no_invented_rewards(self):
        self.seed_food(money=100, anitama=3)
        restaurant.home(self.db, "a", True, now=self.now)
        restaurant.exit_restaurant(self.db, "a", now=self.now)
        self.set_fullness("a", 0.9)
        result = restaurant.give(self.db, "a", 4, allow_sample_defaults=True)
        self.assertEqual(result, {
            "manpuku_rate": 1.0, "osyokujiType": 4,
            "reward": None,
        })
        self.assertEqual(self.resources()[0], (100, 3))
        self.assertEqual(dict(self.resources()[1])[54], 1)
        self.assertEqual(self.state("a"), (
            1.0, "2026-12-13 15:59:58", "2026-12-13 15:59:58", 1,
        ))
        before = self.resources()
        for meal in range(5):
            with self.subTest(meal=meal), self.assertRaises(LookupError):
                restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
        self.assertEqual(self.resources(), before)
        self.assertFalse(restaurant.details(
            self.db, "a", self.catalog, allow_sample_defaults=True,
        )["is_reward_get"])
        self.assertEqual(restaurant.home(
            self.db, "a", True, now=self.now + timedelta(days=1),
        )["manpuku_rate"], 1.0)

    def test_insufficient_resources_and_bad_inputs_do_not_mutate(self):
        self.seed_food(money=99, anitama=restaurant.MAX_INT, num=0)
        before = self.resources()
        for meal in range(5):
            with self.subTest(meal=meal), self.assertRaises(LookupError):
                restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
        for meal in (-1, 5, "1", True, None, 1.5):
            with self.subTest(meal=meal), self.assertRaises(ValueError):
                restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
        for mode in (1, "true", None):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                restaurant.give(self.db, "a", 1, allow_sample_defaults=mode)
        self.assertIsNone(self.state("a"))
        self.assertEqual(self.resources(), before)

    def test_write_failure_rolls_back_food_debit(self):
        self.seed_food(money=100)
        self.set_fullness("a", 0.9)
        before = self.resources()
        with mock.patch.object(database.RestaurantTransaction, "update_restaurant_fullness",
                               side_effect=sqlite3.IntegrityError("rejected")):
            for meal in (0, 4):
                with self.subTest(meal=meal), self.assertRaises(sqlite3.IntegrityError):
                    restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
        self.assertEqual(self.resources(), before)
        self.assertEqual(self.state("a")[0], 0.9)

    def test_concurrent_last_food_and_last_money_cannot_double_spend(self):
        self.seed_food(money=100, num=1)

        def attempt(meal):
            try:
                return restaurant.give(self.db, "a", meal, allow_sample_defaults=True)
            except LookupError:
                return None

        for meal in (0, 4):
            with self.subTest(meal=meal), ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(attempt, [meal] * 4))
            self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertEqual(dict(self.resources()[1])[54], 0)
        self.assertEqual(self.state("a")[0], 0.6)

    def test_decimal_increments_reach_full_without_creating_unneeded_wallet(self):
        self.seed_food(money=1000)
        for _ in range(10):
            result = restaurant.give(self.db, "a", 0, allow_sample_defaults=True)
        self.assertEqual(result["manpuku_rate"], 1.0)
        self.assertEqual(self.resources()[0], (0, 0))
        with database.inventory_transaction(self.db, write=True) as transaction:
            transaction.remove_wallet("a")
            transaction.commit()
        self.set_fullness("a", 0.8)
        result = restaurant.give(self.db, "a", 1, allow_sample_defaults=True)
        self.assertIsNone(result["reward"])
        self.assertIsNone(self.resources()[0])

    def test_concurrent_fullness_crossing_cannot_debit_after_full(self):
        self.seed_food(num=4)
        restaurant.give(self.db, "a", 4, allow_sample_defaults=True)

        def attempt(_):
            try:
                return restaurant.give(self.db, "a", 4, allow_sample_defaults=True)
            except LookupError:
                return None

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(attempt, range(4)))
        successes = [result for result in results if result is not None]
        self.assertEqual(len(successes), 1)
        self.assertIsNone(successes[0]["reward"])
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertEqual(dict(self.resources()[1])[54], 2)
        self.assertEqual(self.state("a")[0], 1.0)


if __name__ == "__main__":
    unittest.main()
