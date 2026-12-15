"""自建剧情素材赠礼；配置与发放规则不代表原版服务器。"""

import hashlib
import json
from pathlib import Path

import database
import server_clock


MAX_INT = 2 ** 31 - 1
INTEGER_FIELDS = (
    "adv_part_id", "event_type", "id", "evolveitem_id", "evolveitem_num",
    "evolveitem_icon", "ctgry_id", "price", "anitama",
)
TEXT_FIELDS = ("title", "msg", "evolveitem_name", "evolveitem_message")


class ItemConflict(Exception):
    pass


def load_catalog(path):
    if not path:
        return {}
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("invalid story gift catalog")
    result = {}
    for entry in entries:
        if (not isinstance(entry, dict)
                or set(entry) != set(INTEGER_FIELDS + TEXT_FIELDS)
                or any(type(entry[k]) is not int or not 0 <= entry[k] <= MAX_INT
                       for k in INTEGER_FIELDS)
                or entry["evolveitem_num"] == 0
                or any(not isinstance(entry[k], str) for k in TEXT_FIELDS)):
            raise ValueError("invalid story gift catalog")
        key = (entry["adv_part_id"], entry["event_type"], entry["id"])
        if key in result:
            raise ValueError("duplicate story gift")
        result[key] = entry
    return result


def initialize(db):
    database.initialize_story_gifts(db)


def _response(transaction, user_id, gift, claimed):
    row = transaction.evolution_item_details(user_id, gift["evolveitem_id"])
    balance = transaction.wallet_balance(user_id)
    return {
        "id": gift["id"], "title": gift["title"], "msg": gift["msg"],
        "money": 0, "moneyNow": balance[0] if balance else 0,
        "friendpoints": 0, "friendpointsNow": 0,
        "em_id": 0, "em_lv": 0, "em_num": 0, "em_name": "", "em_attribute": 0, "em_icon": 0,
        "evolveitem_id": gift["evolveitem_id"], "evolveitem_num": gift["evolveitem_num"],
        "evolveitem_name": gift["evolveitem_name"], "evolveitem_icon": gift["evolveitem_icon"],
        "evolveitem_numNow": row[0] if row else 0,
        "use_item_id": 0, "use_item_num": 0, "use_item_name": "", "use_item_icon": 0,
        "use_item_numNow": 0, "anitama": 0, "isReceived": claimed,
    }


def _gift_hash(gift):
    return hashlib.sha256(json.dumps(gift, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def list_gifts(db, user_id, adv_part_id, event_type, catalog):
    with database.inventory_transaction(db, snapshot=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.story_gift_claims(user_id, adv_part_id, event_type)
        claimed = dict(rows)
        if any(key[:2] == (adv_part_id, event_type) and key[2] in claimed
               and claimed[key[2]] != _gift_hash(gift) for key, gift in catalog.items()):
            raise ItemConflict("changed claimed story gift")
        return {"advPartPresentList": [
            _response(transaction, user_id, gift, key[2] in claimed)
            for key, gift in sorted(catalog.items()) if key[:2] == (adv_part_id, event_type)
        ]}


def claim(db, user_id, adv_part_id, event_type, gift_id, catalog):
    gift = catalog.get((adv_part_id, event_type, gift_id))
    with database.inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        if gift is None:
            raise LookupError("story gift unavailable")
        key = (user_id, adv_part_id, event_type, gift_id)
        claimed = transaction.story_gift_claim(key)
        if claimed is not None and claimed[0] != _gift_hash(gift):
            raise ItemConflict("changed claimed story gift")
        if claimed is None:
            item = transaction.evolution_item_details(user_id, gift["evolveitem_id"])
            properties = (gift["ctgry_id"], gift["evolveitem_icon"], gift["price"],
                          gift["anitama"], gift["evolveitem_name"], gift["evolveitem_message"])
            if item is not None and tuple(item[1:]) != properties:
                raise ItemConflict("conflicting story gift item data")
            count = (item[0] if item else 0) + gift["evolveitem_num"]
            if count > MAX_INT:
                raise OverflowError("evolution item limit exceeded")
            if item:
                transaction.set_gift_item_count(user_id, gift["evolveitem_id"], count)
            else:
                transaction.add_gift_item(user_id, gift["evolveitem_id"], count, server_clock.unix_seconds(), properties)
            transaction.record_story_gift_claim(key, _gift_hash(gift))
        result = {"advPartPresent": _response(transaction, user_id, gift, True)}
        transaction.commit()
        return result
