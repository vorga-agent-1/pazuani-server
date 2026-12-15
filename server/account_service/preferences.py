"""账号设置；初始关闭各选项，原服务默认值未确认。"""

import database


REMOTE_FIELDS = (
    "rem_gacha", "rem_gacha_10", "rem_gacha_boss", "rem_battle",
    "rem_friend", "rem_help", "rem_evo",
)


def initialize(db):
    database.initialize_preferences(db)


def get(db, user_id):
    row = database.read_preferences(db, user_id)
    if row is None:
        return None
    return {"awake_picture": row[0], **dict(zip(REMOTE_FIELDS, row[1:]))}


def set_picture(db, user_id, value):
    database.update_picture_preference(db, user_id, value)


def set_remote(db, user_id, values):
    database.update_remote_preferences(db, user_id, tuple(values[name] for name in REMOTE_FIELDS))
