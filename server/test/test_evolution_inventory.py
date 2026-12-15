import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
import database
import evolution_inventory
import wallet
from unittest import mock
from . import fixtures


class EvolutionInventoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "inventory.sqlite")
        fixtures.create_saves(self.db, [("a", 1), ("b", 1)])
        wallet.initialize(self.db)
        evolution_inventory.initialize(self.db)
        evolution_inventory.initialize(self.db)

    def seed_item(self, user_id="a", quantity=3, price=5, anitama=2):
        fixtures.insert_evolution_item(self.db, user_id, 7, quantity, 123, (4, 8, price, anitama, "素材", "説明"))

    def seed_wallet(self, user_id="a", money=10, anitama=20):
        fixtures.insert_wallet(self.db, user_id, money, anitama)

    def test_stock_shape_missing_save_and_user_isolation(self):
        self.seed_item()
        self.seed_item("b", quantity=8)
        self.assertIsNone(evolution_inventory.stock(self.db, "missing"))
        self.assertEqual(evolution_inventory.stock(self.db, "a"), {"item_array": [{
            "evo_item_id": 7, "evo_item_num": 3, "entry_date": 123, "ctgry_id": 4,
            "icon_id": 8, "price": 5, "anitama": 2, "evolveitem_name": "素材",
            "evolveitem_message": "説明", "got_flag": True,
        }]})
        self.assertEqual(evolution_inventory.stock(self.db, "b")["item_array"][0]["evo_item_num"], 8)

    def test_sale_updates_stock_and_wallet_atomically(self):
        self.seed_item()
        self.seed_wallet()
        self.assertEqual(evolution_inventory.sell(self.db, "a", 7, 2),
                         {"sell_money": 10, "new_money": 20, "sell_anitama": 4, "new_anitama": 24})
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 1)
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 20, "anitama": 24})

    def test_rejections_do_not_change_stock(self):
        self.seed_item()
        self.assertIsNone(evolution_inventory.sell(self.db, "missing", 7, 1))
        self.seed_wallet(money=evolution_inventory.MAX_INT)
        for item_id, num in ((True, 1), (7, True), (7, 0), (7, -1), (-1, 1), (7, 2 ** 31)):
            with self.subTest(item_id=item_id, num=num), self.assertRaises(ValueError):
                evolution_inventory.sell(self.db, "a", item_id, num)
        with self.assertRaises(LookupError):
            evolution_inventory.sell(self.db, "a", 7, 4)
        with self.assertRaises(OverflowError):
            evolution_inventory.sell(self.db, "a", 7, 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 3)

    def test_failure_after_stock_update_rolls_back(self):
        self.seed_item()
        self.seed_wallet()
        with mock.patch.object(database.InventoryTransaction, "update_wallet_balance",
                               side_effect=sqlite3.IntegrityError("rejected")):
            with self.assertRaises(sqlite3.IntegrityError):
                evolution_inventory.sell(self.db, "a", 7, 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 3)

    def test_concurrent_sales_cannot_oversell(self):
        self.seed_item(quantity=1)
        self.seed_wallet()

        def attempt(_):
            try:
                return evolution_inventory.sell(self.db, "a", 7, 1)
            except LookupError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 0)

    def test_first_sale_creates_wallet(self):
        self.seed_item()
        self.assertEqual(evolution_inventory.sell(self.db, "a", 7, 1),
                         {"sell_money": 5, "new_money": 5, "sell_anitama": 2, "new_anitama": 2})
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 5, "anitama": 2})

if __name__ == "__main__":
    unittest.main()
