"""本地进化素材库存；出售单价及余额由本地数据提供，原服务规则未确认。"""

import database


MAX_INT = 2 ** 31 - 1
FIELDS = (
    "evo_item_id", "evo_item_num", "entry_date", "ctgry_id", "icon_id",
    "price", "anitama", "evolveitem_name", "evolveitem_message", "got_flag",
)


def initialize(db):
    database.initialize_evolution_inventory(db)


def stock(db, user_id):
    with database.inventory_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.evolution_items(user_id)
    result = []
    for row in rows:
        item = dict(zip(FIELDS, row))
        item["got_flag"] = bool(item["got_flag"])
        result.append(item)
    return {"item_array": result}


def sell(db, user_id, item_id, num):
    if (type(item_id) is not int or not 0 <= item_id <= MAX_INT
            or type(num) is not int or not 1 <= num <= MAX_INT):
        raise ValueError("invalid evolution item sale")
    with database.inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        item = transaction.evolution_item_sale_data(user_id, item_id)
        if item is None or item[0] < num:
            raise LookupError("insufficient evolution items")
        transaction.ensure_wallet(user_id)
        wallet = transaction.wallet_balance(user_id)
        sell_money, sell_anitama = item[1] * num, item[2] * num
        new_money, new_anitama = wallet[0] + sell_money, wallet[1] + sell_anitama
        if new_money > MAX_INT or new_anitama > MAX_INT:
            raise OverflowError("item wallet limit exceeded")
        transaction.deduct_evolution_items(user_id, item_id, num)
        transaction.update_wallet_balance(user_id, new_money, new_anitama)
        transaction.commit()
        return {"sell_money": sell_money, "new_money": new_money,
                "sell_anitama": sell_anitama, "new_anitama": new_anitama}
