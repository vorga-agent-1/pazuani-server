"""共享测试数据准备。"""

import database


def create_saves(path, saves):
    database.initialize_saves(path)
    for user_id, character_id in saves:
        database.create_save(path, user_id, character_id)


def insert_wallet(path, user_id, money, anitama):
    with database.inventory_transaction(path, write=True) as transaction:
        transaction.create_wallet(user_id, money, anitama)
        transaction.commit()


def insert_evolution_item(path, user_id, item_id, count, timestamp, properties):
    with database.inventory_transaction(path, write=True) as transaction:
        transaction.add_gift_item(user_id, item_id, count, timestamp, properties)
        transaction.commit()


def update_wallet(path, user_id, money, anitama):
    with database.inventory_transaction(path, write=True) as transaction:
        transaction.update_wallet_balance(user_id, money, anitama)
        transaction.commit()
