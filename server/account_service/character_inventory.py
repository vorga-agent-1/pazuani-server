"""自建角色库存和编队存储；授予数据、槽位规则和原服务规则尚未确认。"""

import json

import database


MAX_INT = 2 ** 31 - 1


class InventoryConflict(LookupError):
    pass


def initialize(db):
    database.initialize_character_inventory(db)


def _integer(value):
    return type(value) is int and 0 <= value <= MAX_INT


def starter_inventory_initialized(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        return transaction.starter_inventory_initialized(user_id)


def _encode_character(character):
    if (not isinstance(character, dict) or not _integer(character.get("char_id"))
            or not _integer(character.get("serial_no"))
            or not _integer(character.get("lv")) or character["lv"] == 0
            or not _integer(character.get("exp"))
            or not isinstance(character.get("param"), dict)
            or character["param"].get("em_id") != character["char_id"]
            or type(character["param"].get("em_id")) is not int):
        raise ValueError("invalid character instance")
    try:
        data = json.dumps(character, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        json.loads(data)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("invalid character instance") from None
    return data


def grant(db, user_id, character):
    """仅供服务内部授予已经准备好的实例，不提供客户端授予接口。"""
    data = _encode_character(character)
    with database.character_inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.commit()
        return True


def initialize_starter_inventory(db, user_id, character):
    """由已有存档及模拟教程角色初始化，不覆盖现有库存或编队。"""
    data = _encode_character(character)
    with database.character_inventory_transaction(db, write=True, auto_commit=True) as transaction:
        row = transaction.starter_character(user_id)
        if row is None:
            return None
        if transaction.starter_inventory_initialized(user_id):
            return True
        if row[0] != character["char_id"]:
            raise ValueError("starter character does not match save")
        if transaction.has_inventory_or_formation(user_id):
            raise InventoryConflict("character inventory already initialized")
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.initialize_starter_formation(user_id, character["char_id"], character["serial_no"])
        return True


def stock(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.character_stock(user_id)
        return {"stock_array": [json.loads(row[0]) for row in rows]}


def mypage_stock(db, user_id):
    result = stock(db, user_id)
    return None if result is None else {"stockCharaList": result["stock_array"]}


def count(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        return {"num": transaction.character_count(user_id)}


def save_formation(db, user_id, equip_tbl_id, tables):
    """内部规范格式为 tblId 和 slotList；None 表示保留当前选择或空槽。"""
    if (equip_tbl_id is not None and not _integer(equip_tbl_id)) or not isinstance(tables, list):
        raise ValueError("invalid formation")
    seen_tables = set()
    for table in tables:
        if (not isinstance(table, dict) or set(table) != {"tblId", "slotList"}
                or not _integer(table["tblId"]) or table["tblId"] in seen_tables
                or not isinstance(table["slotList"], list)):
            raise ValueError("invalid formation table")
        seen_tables.add(table["tblId"])
        seen_characters = set()
        for slot in table["slotList"]:
            if slot is None:
                continue
            if (not isinstance(slot, dict) or set(slot) != {"id", "sn"}
                    or not _integer(slot["id"]) or not _integer(slot["sn"])):
                raise ValueError("invalid formation slot")
            key = (slot["id"], slot["sn"])
            if key in seen_characters:
                raise ValueError("duplicate formation character")
            seen_characters.add(key)
    with database.character_inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        if equip_tbl_id is None:
            current = transaction.selected_formation(user_id)
            if current is None:
                raise LookupError("formation not initialized")
            equip_tbl_id = current[0]
        for table in tables:
            for slot in table["slotList"]:
                if slot is not None and not transaction.owns_character(user_id, slot["id"], slot["sn"]):
                    raise LookupError("formation character not owned")
        for table in tables:
            table_id = table["tblId"]
            transaction.replace_formation(user_id, table_id, table["slotList"])
        if not transaction.formation_exists(user_id, equip_tbl_id):
            raise LookupError("selected formation not found")
        transaction.select_formation(user_id, equip_tbl_id)
        transaction.commit()
        return True


def equip_data(db, user_id):
    with database.character_inventory_transaction(db, snapshot=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        selected = transaction.selected_formation(user_id)
        if selected is None:
            raise LookupError("formation not initialized")
        rows = transaction.formation_data(user_id)
        tables = []
        for table_id, position, data in rows:
            if not tables or tables[-1]["tbl_id"] != table_id:
                tables.append({"tbl_id": table_id, "charaList": []})
            if position is not None:
                tables[-1]["charaList"].append({"char_id": -1} if data is None else json.loads(data))
        return {"equipData": {"equip_tbl_id": selected[0], "tbl_list": tables}}


def home_party(db, user_id):
    equipment = equip_data(db, user_id)
    if equipment is None:
        return None
    data = equipment["equipData"]
    selected = next((table for table in data["tbl_list"]
                     if table["tbl_id"] == data["equip_tbl_id"]), None)
    if selected is None:
        raise LookupError("formation not initialized")
    party = []
    for character in selected["charaList"]:
        if character["char_id"] == -1:
            continue
        param = character.get("param")
        if (not isinstance(param, dict)
                or not _integer(param.get("model_id"))
                or not _integer(param.get("em_attribute"))):
            raise LookupError("character appearance unavailable")
        party.append({"iImageNo": param["model_id"], "iAttribute": param["em_attribute"]})
    if not party:
        raise LookupError("formation has no characters")
    return party
