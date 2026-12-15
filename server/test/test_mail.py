import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
import database
import mail
import wallet
from . import fixtures


class MailTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "mail.sqlite")
        fixtures.create_saves(self.db, [("a", 1), ("b", 2)])
        wallet.initialize(self.db)
        mail.initialize(self.db)
        mail.initialize(self.db)

    def insert_mail(self, user_id, uid, subject="subject", body="body",
                    received_at="2026-01-01", is_html=0, opened=0):
        mail.deliver(self.db, user_id, uid, subject, body, received_at, bool(is_html))
        if opened:
            mail.open_mail(self.db, user_id, uid)

    def test_listing_pagination_and_user_isolation(self):
        for i in range(23):
            self.insert_mail("a", f"{i:02}", received_at=f"2026-01-{i + 1:02}",
                             opened=i % 2)
        self.insert_mail("b", "other")
        first = mail.list_mail(self.db, "a", 1)
        self.assertEqual((first["pageNo"], first["pageNum"], first["newMailNum"]), (1, 2, 12))
        self.assertEqual(len(first["mailList"]), 20)
        self.assertEqual(first["mailList"][0],
                         {"read": False, "receive": "2026-01-23",
                          "subject": "subject", "uid": "22"})
        self.assertEqual([item["uid"] for item in mail.list_mail(self.db, "a", 2)["mailList"]],
                         ["02", "01", "00"])
        self.assertEqual(mail.list_mail(self.db, "a", 3)["mailList"], [])
        self.assertEqual(mail.count(self.db, "b"), {"notOpenNum": 1})

    def test_empty_missing_and_invalid_requests(self):
        self.assertEqual(mail.list_mail(self.db, "a", 1),
                         {"mailList": [], "pageNo": 1, "pageNum": 1, "newMailNum": 0})
        self.assertIsNone(mail.count(self.db, "missing"))
        self.assertIsNone(mail.list_mail(self.db, "missing", 1))
        self.assertIsNone(mail.open_mail(self.db, "missing", "id"))
        self.assertIsNone(mail.open_all(self.db, "missing"))
        for page in (0, -1, True, 2 ** 31, "1", None):
            with self.subTest(page=page), self.assertRaises(ValueError):
                mail.list_mail(self.db, "a", page)
        for uid in ("", None, 1):
            with self.subTest(uid=uid), self.assertRaises(ValueError):
                mail.open_mail(self.db, "a", uid)
        with self.assertRaises(LookupError):
            mail.open_mail(self.db, "a", "missing")

    def test_open_is_persistent_idempotent_and_isolated(self):
        self.insert_mail("a", "same", "标题", "<b>正文</b>", is_html=1)
        self.insert_mail("b", "same")
        expected = {
            "mail": {"subject": "标题", "body": "<b>正文</b>", "isHTML": True},
            "money": 0, "anitama": 0, "updateChara": False, "updateItem": False,
            "updateEvo": False, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }
        self.assertEqual(mail.open_mail(self.db, "a", "same"), expected)
        self.assertEqual(mail.open_mail(self.db, "a", "same"), expected)
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 0})
        self.assertTrue(mail.list_mail(self.db, "a", 1)["mailList"][0]["read"])
        self.assertEqual(mail.count(self.db, "b"), {"notOpenNum": 1})

    def test_open_all_is_atomic_and_leaves_other_users_untouched(self):
        self.insert_mail("a", "one")
        self.insert_mail("a", "two")
        self.insert_mail("b", "other")
        def fail_second(transaction, user_id):
            transaction.mark_mail_opened(user_id, "one")
            raise sqlite3.IntegrityError("rejected")

        with mock.patch.object(database.MailTransaction, "mark_all_mail_opened", fail_second):
            with self.assertRaises(sqlite3.IntegrityError):
                mail.open_all(self.db, "a")
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 2})
        expected = {"money": 0, "anitama": 0, "gachaPossible": False,
                    "getAdvPartStageNameList": [], "getAdvPartCharaNameList": []}
        self.assertEqual(mail.open_all(self.db, "a"), expected)
        self.assertEqual(mail.open_all(self.db, "a"), expected)
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 0})
        self.assertEqual(mail.count(self.db, "b"), {"notOpenNum": 1})

    def test_concurrent_reads_do_not_lose_state(self):
        for i in range(10):
            self.insert_mail("a", str(i))
        with ThreadPoolExecutor(max_workers=5) as executor:
            results = list(executor.map(lambda i: mail.open_mail(self.db, "a", str(i)), range(10)))
        self.assertEqual(len(results), 10)
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 0})

    def test_delivery_retry_and_claim_once_in_shared_wallet(self):
        fixtures.insert_wallet(self.db, "a", 7, 11)
        args = (self.db, "a", "gift", "标题", "正文", "2026-01-01", False)
        self.assertTrue(mail.deliver(*args, money=5, anitama=3))
        self.assertTrue(mail.deliver(*args, money=5, anitama=3))
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 1})
        with self.assertRaises(ValueError):
            mail.deliver(*args, money=6, anitama=3)
        result = mail.open_mail(self.db, "a", "gift")
        self.assertEqual((result["money"], result["anitama"]), (5, 3))
        self.assertEqual(mail.open_mail(self.db, "a", "gift")["money"], 0)
        self.assertTrue(mail.deliver(*args, money=5, anitama=3))
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 0})
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 12, "anitama": 14})

    def test_delivery_rejects_bad_values_and_preserves_existing_mail(self):
        args = (self.db, "a", "gift", "subject", "body", "date", False)
        self.assertIsNone(mail.deliver(self.db, "missing", "uid", "", "", "", False))
        for kwargs in ({"money": -1}, {"money": True}, {"anitama": mail.MAX_INT + 1},
                       {"attachment": {"item_id": 1}}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                mail.deliver(*args, **kwargs)
        with self.assertRaises(ValueError):
            mail.deliver(self.db, "a", "gift", "", "", "", 1)
        self.insert_mail("a", "existing")
        with self.assertRaises(ValueError):
            mail.deliver(self.db, "a", "existing", "changed", "body", "2026-01-01", False)
        self.assertEqual(mail.open_mail(self.db, "a", "existing")["money"], 0)

    def test_open_all_claims_once_and_isolates_users(self):
        for user, uid, money, anitama in (("a", "x", 5, 1), ("a", "y", 7, 2),
                                         ("b", "x", 9, 4)):
            mail.deliver(self.db, user, uid, "", "", "", False, money=money, anitama=anitama)
        self.assertEqual((mail.open_mail(self.db, "a", "x")["money"]), 5)
        result = mail.open_all(self.db, "a")
        self.assertEqual((result["money"], result["anitama"]), (7, 2))
        self.assertEqual(mail.open_all(self.db, "a")["money"], 0)
        self.assertEqual(mail.count(self.db, "b"), {"notOpenNum": 1})
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 12, "anitama": 3})
        with database.inventory_transaction(self.db) as transaction:
            self.assertIsNone(transaction.wallet_balance("b"))

    def test_overflow_and_update_failure_roll_back_claim(self):
        mail.deliver(self.db, "a", "gift", "", "", "", False, money=1)
        fixtures.insert_wallet(self.db, "a", mail.MAX_INT, 0)
        with self.assertRaises(OverflowError):
            mail.open_all(self.db, "a")
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 1})
        fixtures.update_wallet(self.db, "a", 0, 0)
        with mock.patch.object(database.MailTransaction, "mark_mail_opened",
                               side_effect=sqlite3.IntegrityError("rejected")):
            with self.assertRaises(sqlite3.IntegrityError):
                mail.open_mail(self.db, "a", "gift")
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 0, "anitama": 0})
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 1})
        self.assertEqual(mail.open_mail(self.db, "a", "gift")["money"], 1)

    def test_concurrent_single_and_all_claim_exactly_once(self):
        mail.deliver(self.db, "a", "gift", "", "", "", False, money=10, anitama=2)
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(
                lambda i: (mail.open_mail(self.db, "a", "gift") if i % 2
                           else mail.open_all(self.db, "a")), range(16)))
        self.assertEqual(sum(result["money"] for result in results), 10)
        self.assertEqual(sum(result["anitama"] for result in results), 2)
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 10, "anitama": 2})

    def test_delivery_atomic_and_concurrent_idempotency(self):
        args = (self.db, "a", "gift", "subject", "body", "date", False)
        with mock.patch.object(database.MailTransaction, "add_mail_reward",
                               side_effect=sqlite3.IntegrityError("rejected")):
            with self.assertRaises(sqlite3.IntegrityError):
                mail.deliver(*args, money=3)
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 0})
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: mail.deliver(*args, money=3), range(12)))
        self.assertEqual(results, [True] * 12)
        self.assertEqual(mail.count(self.db, "a"), {"notOpenNum": 1})


if __name__ == "__main__":
    unittest.main()
