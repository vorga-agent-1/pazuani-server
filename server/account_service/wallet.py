"""测试账号的共享余额；初始余额为测试规则。"""

import database


def initialize(db):
    database.initialize_wallets(db)


def balance(db, user_id):
    row = database.read_wallet_balance(db, user_id)
    return None if row is None else {"money": row[0], "anitama": row[1]}
