"""本地邮件领域；原服务端排序、分页、投递和奖励规则未确认。

调用方负责身份验证、初始化存档表、共享钱包表和本模块附件表，以及 HTTP 映射。
分页从 1 开始，每页 20 条，按接收时间文本及 uid 降序；空邮箱仍有第 1 页。
本地投递只支持无附件和货币附件；money 和 anitama 为本次领取增量。
不存在的存档返回 None，不存在的邮件抛出 LookupError，错误参数抛出 ValueError。
"""

import database


PAGE_SIZE = 20
MAX_INT = 2 ** 31 - 1


def initialize(db):
    database.initialize_mail_rewards(db)


def deliver(db, user_id, uid, subject, body, received_at, is_html, *, money=0, anitama=0):
    """本地投递；相同 uid 与内容可重试，内容冲突时不覆盖已有邮件。"""
    if (not isinstance(uid, str) or not uid
            or any(not isinstance(value, str) for value in (subject, body, received_at))
            or type(is_html) is not bool
            or any(type(value) is not int or not 0 <= value <= MAX_INT
                   for value in (money, anitama))):
        raise ValueError("invalid mail delivery")
    with database.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        existing = transaction.delivered_mail(user_id, uid)
        if existing is not None:
            if existing != (subject, body, received_at, int(is_html), money, anitama):
                raise ValueError("conflicting mail delivery")
            return True
        transaction.deliver_mail(user_id, uid, subject, body, received_at, int(is_html), money, anitama)
        return True


def _claim(transaction, user_id, uid=None):
    rewards = transaction.unclaimed_rewards(user_id, uid)
    money = sum(row[1] for row in rewards)
    anitama = sum(row[2] for row in rewards)
    if money > MAX_INT or anitama > MAX_INT:
        raise OverflowError("mail reward limit exceeded")
    if money or anitama:
        wallet = transaction.wallet_balance(user_id)
        old_money, old_anitama = wallet if wallet is not None else (0, 0)
        if old_money + money > MAX_INT or old_anitama + anitama > MAX_INT:
            raise OverflowError("wallet limit exceeded")
        if wallet is None:
            transaction.create_wallet(user_id, money, anitama)
        else:
            transaction.update_wallet_balance(user_id, old_money + money, old_anitama + anitama)
    transaction.mark_rewards_claimed(user_id, rewards)
    return money, anitama


def count(db, user_id):
    with database.mail_transaction(db) as transaction:
        row = transaction.unread_count(user_id)
        return None if row is None else {"notOpenNum": row[0]}


def list_mail(db, user_id, page):
    if type(page) is not int or not 1 <= page < 2 ** 31:
        raise ValueError("invalid mail page")
    with database.mail_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        total, unread = transaction.mail_counts(user_id)
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        rows = transaction.mail_page(user_id, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        return {
            "mailList": [
                {"read": bool(opened), "receive": received_at, "subject": subject, "uid": uid}
                for opened, received_at, subject, uid in rows
            ],
            "pageNo": page, "pageNum": pages, "newMailNum": unread,
        }


def open_mail(db, user_id, uid):
    if not isinstance(uid, str) or not uid:
        raise ValueError("invalid mail uid")
    with database.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        row = transaction.mail_content(user_id, uid)
        if row is None:
            raise LookupError("mail not found")
        money, anitama = _claim(transaction, user_id, uid)
        transaction.mark_mail_opened(user_id, uid)
        return {
            "mail": {"subject": row[0], "body": row[1], "isHTML": bool(row[2])},
            "money": money, "anitama": anitama, "updateChara": False,
            "updateItem": False, "updateEvo": False, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }


def open_all(db, user_id):
    with database.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        money, anitama = _claim(transaction, user_id)
        transaction.mark_all_mail_opened(user_id)
        return {
            "money": money, "anitama": anitama, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }
