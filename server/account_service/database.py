"""服务端数据库操作。"""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


def _load_statements():
    statements = {}
    name = None
    lines = []
    for line in Path(__file__).with_name("statements.sql").read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name: "):
            if name is not None:
                statements[name] = "\n".join(lines).strip()
            name = line.removeprefix("-- name: ").strip()
            if not name or name in statements:
                raise ValueError("invalid or duplicate database statement name")
            lines = []
        elif name is None:
            if line.strip():
                raise ValueError("database statement file must start with a name")
        else:
            lines.append(line)
    if name is not None:
        statements[name] = "\n".join(lines).strip()
    if not statements or any(not statement for statement in statements.values()):
        raise ValueError("database statement file is empty or incomplete")
    return statements


_STATEMENTS = _load_statements()


def _sql(name):
    return _STATEMENTS[name]


@contextmanager
def connect(path, *, isolation_level=""):
    with closing(sqlite3.connect(path, timeout=10, isolation_level=isolation_level)) as connection:
        yield connection


def _require_save(connection, user_id):
    if connection.execute(
        _sql("_require_save_01"), (user_id,)
    ).fetchone() is None:
        raise sqlite3.IntegrityError("player save not found")


def initialize_accounts(path):
    with connect(path) as connection:
        connection.executescript(_sql("initialize_accounts_01"))


def create_account(path, username, salt, password_hash):
    with connect(path) as connection:
        cursor = connection.execute(
            _sql("create_account_01"),
            (username, salt, password_hash),
        )
        connection.commit()
        return cursor.lastrowid


def account_credentials(path, username):
    with connect(path) as connection:
        return connection.execute(
            _sql("account_credentials_01"), (username,)
        ).fetchone()


def create_account_session(path, token_hash, account_id, expires_at, now):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01"))
        if connection.execute(_sql("create_account_session_02"), (account_id,)).fetchone() is None:
            raise sqlite3.IntegrityError("account not found")
        connection.execute(_sql("create_account_session_03"), (now,))
        connection.execute(
            _sql("create_account_session_04"),
            (token_hash, account_id, expires_at),
        )
        connection.commit()


def find_account_session(path, token_hash, now):
    with connect(path) as connection:
        return connection.execute(
            _sql("find_account_session_01"), (token_hash, now)
        ).fetchone()


def revoke_account_session(path, token_hash, now):
    with connect(path) as connection:
        cursor = connection.execute(
            _sql("revoke_account_session_01"), (token_hash, now)
        )
        valid = cursor.rowcount == 1
        connection.commit()
        return valid


def initialize_preferences(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_preferences_01")
        )
        connection.commit()


def read_preferences(path, user_id):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_preferences_01"), (user_id,)
        ).fetchone()


def update_picture_preference(path, user_id, value):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("update_picture_preference_01"),
            (user_id, value),
        )
        connection.commit()


def update_remote_preferences(path, user_id, values):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("update_remote_preferences_01"),
            (user_id, *values),
        )
        connection.commit()


def initialize_wallets(path):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01"))
        connection.execute(
            _sql("initialize_wallets_01")
        )
        connection.commit()


def read_wallet_balance(path, user_id):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_wallet_balance_01"), (user_id,)
        ).fetchone()


def initialize_device_identities(path):
    with connect(path) as connection:
        connection.executescript(
            _sql("initialize_device_identities_01")
        )
        connection.commit()


def create_device_identity(path, token_hash, device_hash):
    with connect(path) as connection:
        cursor = connection.execute(
            _sql("create_device_identity_01"),
            (token_hash, device_hash),
        )
        connection.commit()
        return cursor.lastrowid


class DeviceIdentityTransaction:
    def __init__(self, connection):
        self._connection = connection

    def device_hash(self, user_id, token_hash):
        row = self._connection.execute(
            _sql("deviceidentitytransaction_device_hash_01"),
            (user_id, token_hash),
        ).fetchone()
        return None if row is None else row[0]

    def session_hash(self, user_id):
        row = self._connection.execute(
            _sql("deviceidentitytransaction_session_hash_01"), (user_id,)
        ).fetchone()
        return None if row is None else row[0]

    def save_session(self, user_id, session_hash):
        if self._connection.execute(
            _sql("deviceidentitytransaction_save_session_01"), (user_id,)
        ).fetchone() is None:
            raise sqlite3.IntegrityError("device identity not found")
        self._connection.execute(
            _sql("deviceidentitytransaction_save_session_02"),
            (user_id, session_hash),
        )

    def revoke_session(self, user_id):
        self._connection.execute(_sql("deviceidentitytransaction_revoke_session_01"), (user_id,))

    def commit(self):
        self._connection.commit()


@contextmanager
def device_identity_transaction(path, *, write=False):
    with connect(path) as connection:
        if write:
            connection.execute(_sql("create_account_session_01"))
        yield DeviceIdentityTransaction(connection)


def initialize_game_state(path):
    with connect(path) as connection:
        connection.executescript(_sql("initialize_game_state_01"))


class GameStateTransaction:
    def __init__(self, connection):
        self._connection = connection

    def open_profile(self, account_id, team, unlocked):
        if self._connection.execute(
            _sql("create_account_session_02"), (account_id,)
        ).fetchone() is None:
            raise sqlite3.IntegrityError("account not found")
        self._connection.execute(
            _sql("gamestatetransaction_open_profile_01"),
            (account_id, team, unlocked, "[]"),
        )
        return self._connection.execute(
            _sql("gamestatetransaction_open_profile_02"),
            (account_id,),
        ).fetchone()

    def active_battle(self, account_id):
        return self._connection.execute(
            _sql("gamestatetransaction_active_battle_01"),
            (account_id,),
        ).fetchone()

    def update_team(self, account_id, team):
        self._connection.execute(
            _sql("gamestatetransaction_update_team_01"), (team, account_id)
        )

    def create_battle(self, battle_id, account_id, stage):
        if self._connection.execute(
            _sql("create_account_session_02"), (account_id,)
        ).fetchone() is None:
            raise sqlite3.IntegrityError("account not found")
        self._connection.execute(
            _sql("gamestatetransaction_create_battle_01"),
            (battle_id, account_id, stage),
        )

    def battle_result(self, battle_id, account_id):
        return self._connection.execute(
            _sql("gamestatetransaction_battle_result_01"),
            (battle_id, account_id),
        ).fetchone()

    def update_progress(self, account_id, unlocked, cleared):
        self._connection.execute(
            _sql("gamestatetransaction_update_progress_01"),
            (unlocked, cleared, account_id),
        )

    def complete_battle(self, battle_id, outcome, response):
        self._connection.execute(
            _sql("gamestatetransaction_complete_battle_01"),
            (outcome, response, battle_id),
        )


@contextmanager
def _write_transaction(path, *, isolation_level=""):
    with connect(path, isolation_level=isolation_level) as connection:
        connection.execute(_sql("create_account_session_01"))
        with connection:
            yield connection


@contextmanager
def game_state_transaction(path):
    with _write_transaction(path, isolation_level=None) as connection:
        yield GameStateTransaction(connection)


def initialize_recovery(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_recovery_01")
        )
        connection.commit()


class RecoveryTransaction:
    def __init__(self, connection):
        self._connection = connection

    def initial_bp(self, user_id):
        return self._connection.execute(
            _sql("recoverytransaction_initial_bp_01"), (user_id,)
        ).fetchone()

    def read(self, user_id):
        return self._connection.execute(
            _sql("recoverytransaction_read_01"), (user_id,)
        ).fetchone()

    def save(self, user_id, stamina, stamina_anchor, bp, bp_anchor, policy):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("recoverytransaction_save_01"),
            (user_id, stamina, stamina_anchor, bp, bp_anchor, *policy)
        )


@contextmanager
def recovery_transaction(path):
    with _write_transaction(path) as connection:
        yield RecoveryTransaction(connection)


def initialize_gacha(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_gacha_01")
        )


def _starter_character(connection, user_id):
    return connection.execute(
        _sql("_starter_character_01"), (user_id,)
    ).fetchone()


def _add_character(connection, user_id, character_id, serial_no, data):
    _require_save(connection, user_id)
    connection.execute(
        _sql("_add_character_01"),
        (user_id, character_id, serial_no, data),
    )


class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection

    def previous_draw(self, user_id, request_id):
        return self._connection.execute(
            _sql("gachatransaction_previous_draw_01"),
            (user_id, request_id),
        ).fetchone()

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def first_owned_character(self, user_id, character_id):
        return self._connection.execute(
            _sql("gachatransaction_first_owned_character_01"),
            (user_id, character_id),
        ).fetchone()

    def inventory_capacity(self, user_id, character_id):
        return self._connection.execute(
            _sql("gachatransaction_inventory_capacity_01"), (character_id, user_id)
        ).fetchone()

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def record_draw(self, user_id, request_id, count, result):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("gachatransaction_record_draw_01"),
            (user_id, request_id, count, result),
        )


@contextmanager
def gacha_transaction(path):
    with _write_transaction(path) as connection:
        yield GachaTransaction(connection)


def initialize_evolution_inventory(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_evolution_inventory_01")
        )
        connection.commit()


def initialize_story_gifts(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_story_gifts_01")
        )
        connection.commit()


class InventoryTransaction:
    def __init__(self, connection):
        self._connection = connection

    def save_exists(self, user_id):
        return self._connection.execute(
            _sql("_require_save_01"), (user_id,)
        ).fetchone() is not None

    def evolution_items(self, user_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_items_01"),
            (user_id,),
        ).fetchall()

    def evolution_item_sale_data(self, user_id, item_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_item_sale_data_01"), (user_id, item_id),
        ).fetchone()

    def ensure_wallet(self, user_id):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_ensure_wallet_01"),
            (user_id,),
        )

    def wallet_balance(self, user_id):
        return self._connection.execute(
            _sql("inventorytransaction_wallet_balance_01"), (user_id,)
        ).fetchone()

    def create_wallet(self, user_id, money, anitama):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_create_wallet_01"),
            (user_id, money, anitama)
        )

    def deduct_evolution_items(self, user_id, item_id, num):
        self._connection.execute(
            _sql("inventorytransaction_deduct_evolution_items_01"), (num, user_id, item_id),
        )

    def update_wallet_balance(self, user_id, money, anitama):
        self._connection.execute(
            _sql("inventorytransaction_update_wallet_balance_01"),
            (money, anitama, user_id),
        )

    def remove_wallet(self, user_id):
        self._connection.execute(_sql("inventorytransaction_remove_wallet_01"), (user_id,))

    def story_gift_claims(self, user_id, adv_part_id, event_type):
        return self._connection.execute(
            _sql("inventorytransaction_story_gift_claims_01"),
            (user_id, adv_part_id, event_type),
        ).fetchall()

    def story_gift_claim(self, key):
        return self._connection.execute(
            _sql("inventorytransaction_story_gift_claim_01"), key
        ).fetchone()

    def evolution_item_details(self, user_id, item_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_item_details_01"),
            (user_id, item_id),
        ).fetchone()

    def set_gift_item_count(self, user_id, item_id, count):
        self._connection.execute(
            _sql("inventorytransaction_set_gift_item_count_01"), (count, user_id, item_id),
        )

    def add_gift_item(self, user_id, item_id, count, timestamp, properties):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_add_gift_item_01"),
            (user_id, item_id, count, timestamp, *properties),
        )

    def record_story_gift_claim(self, key, gift_hash):
        _require_save(self._connection, key[0])
        self._connection.execute(
            _sql("inventorytransaction_record_story_gift_claim_01"), (*key, gift_hash)
        )

    def commit(self):
        self._connection.commit()


@contextmanager
def inventory_transaction(path, *, write=False, snapshot=False):
    with connect(path) as connection:
        if write:
            connection.execute(_sql("create_account_session_01"))
        elif snapshot:
            connection.execute(_sql("inventory_transaction_01"))
        yield InventoryTransaction(connection)


def initialize_mail_rewards(path):
    with _write_transaction(path) as connection:
        connection.execute(
            _sql("initialize_mail_rewards_01")
        )


class MailTransaction(InventoryTransaction):
    def delivered_mail(self, user_id, uid):
        return self._connection.execute(
            _sql("mailtransaction_delivered_mail_01"),
            (user_id, uid)
        ).fetchone()

    def deliver_mail(self, user_id, uid, subject, body, received_at, is_html, money, anitama):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("mailtransaction_deliver_mail_01"),
            (user_id, uid, subject, body, received_at, is_html)
        )
        self.add_mail_reward(user_id, uid, money, anitama)

    def add_mail_reward(self, user_id, uid, money, anitama):
        if self._connection.execute(
            _sql("mailtransaction_add_mail_reward_01"), (user_id, uid)
        ).fetchone() is None:
            raise sqlite3.IntegrityError("mail not found")
        self._connection.execute(
            _sql("mailtransaction_add_mail_reward_02"),
            (user_id, uid, money, anitama)
        )

    def unclaimed_rewards(self, user_id, uid):
        if uid is not None:
            return self._connection.execute(_sql("unclaimed_rewards_one"), (user_id, uid)).fetchall()
        return self._connection.execute(_sql("unclaimed_rewards_all"), (user_id,)).fetchall()

    def mark_rewards_claimed(self, user_id, rewards):
        self._connection.executemany(
            _sql("mailtransaction_mark_rewards_claimed_01"),
            ((user_id, reward[0]) for reward in rewards)
        )

    def unread_count(self, user_id):
        return self._connection.execute(
            _sql("mailtransaction_unread_count_01"), (user_id,)
        ).fetchone()

    def mail_counts(self, user_id):
        return self._connection.execute(
            _sql("mailtransaction_mail_counts_01"), (user_id,)
        ).fetchone()

    def mail_page(self, user_id, limit, offset):
        return self._connection.execute(
            _sql("mailtransaction_mail_page_01"),
            (user_id, limit, offset)
        ).fetchall()

    def mail_content(self, user_id, uid):
        return self._connection.execute(
            _sql("mailtransaction_mail_content_01"), (user_id, uid)
        ).fetchone()

    def mark_mail_opened(self, user_id, uid):
        self._connection.execute(
            _sql("mailtransaction_mark_mail_opened_01"),
            (user_id, uid)
        )

    def mark_all_mail_opened(self, user_id):
        self._connection.execute(
            _sql("mailtransaction_mark_all_mail_opened_01"),
            (user_id,)
        )


@contextmanager
def mail_transaction(path, *, write=False):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01") if write else _sql("inventory_transaction_01"))
        with connection:
            yield MailTransaction(connection)


def initialize_restaurant(path):
    with connect(path) as connection:
        connection.executescript(_sql("initialize_restaurant_01"))


class RestaurantTransaction(InventoryTransaction):
    def state(self, user_id):
        return self._connection.execute(
            _sql("restauranttransaction_state_01"), (user_id,)
        ).fetchone()

    def restaurant_details(self, user_id):
        return self._connection.execute(
            _sql("restauranttransaction_restaurant_details_01"), (user_id,),
        ).fetchone()

    def restaurant_fullness(self, user_id):
        return self._connection.execute(
            _sql("restauranttransaction_restaurant_fullness_01"), (user_id,),
        ).fetchone()

    def spend_money(self, user_id, amount):
        return self._connection.execute(
            _sql("restauranttransaction_spend_money_01"),
            (amount, user_id, amount),
        ).rowcount

    def consume_item(self, user_id, item_id):
        return self._connection.execute(
            _sql("restauranttransaction_consume_item_01"), (user_id, item_id),
        ).rowcount

    def update_restaurant_fullness(self, user_id, rate):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("restauranttransaction_update_restaurant_fullness_01"),
            (user_id, rate),
        )

    def record_restaurant_home(self, user_id, timestamp, countdown):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("restauranttransaction_record_restaurant_home_01"),
            (user_id, timestamp, countdown),
        )
        return self._connection.execute(
            _sql("restauranttransaction_record_restaurant_home_02"), (user_id,)
        ).fetchone()[0]

    def record_restaurant_exit(self, user_id, timestamp):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("restauranttransaction_record_restaurant_exit_01"),
            (user_id, timestamp),
        )


@contextmanager
def restaurant_transaction(path, *, write=False):
    with connect(path) as connection:
        connection.execute(_sql("create_account_session_01") if write else _sql("inventory_transaction_01"))
        with connection:
            yield RestaurantTransaction(connection)


def initialize_character_inventory(path):
    with connect(path) as connection:
        connection.executescript(_sql("initialize_character_inventory_01"))


class CharacterInventoryTransaction(InventoryTransaction):
    def starter_inventory_initialized(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_starter_inventory_initialized_01"), (user_id,)
        ).fetchone() is not None

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def has_inventory_or_formation(self, user_id):
        for table in ("character_instances", "character_formation",
                      "character_formation_tables"):
            if self._connection.execute(
                _sql("has_inventory_" + table), (user_id,)
            ).fetchone():
                return True
        return False

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def initialize_starter_formation(self, user_id, character_id, serial_no):
        if not self.owns_character(user_id, character_id, serial_no):
            raise sqlite3.IntegrityError("character not owned")
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_01"), (user_id,))
        self._connection.execute(
            _sql("characterinventorytransaction_initialize_starter_formation_02"),
            (user_id, character_id, serial_no),
        )
        for position in range(1, 5):
            self._connection.execute(
                _sql("characterinventorytransaction_initialize_starter_formation_03"),
                (user_id, position),
            )
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_04"), (user_id,))
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_05"), (user_id,))

    def character_stock(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_character_stock_01"),
            (user_id,),
        ).fetchall()

    def character_count(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_character_count_01"), (user_id,)
        ).fetchone()[0]

    def selected_formation(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_selected_formation_01"), (user_id,)
        ).fetchone()

    def owns_character(self, user_id, character_id, serial_no):
        return self._connection.execute(
            _sql("characterinventorytransaction_owns_character_01"),
            (user_id, character_id, serial_no),
        ).fetchone() is not None

    def replace_formation(self, user_id, table_id, slots):
        _require_save(self._connection, user_id)
        if any(slot is not None and not self.owns_character(user_id, slot["id"], slot["sn"])
               for slot in slots):
            raise sqlite3.IntegrityError("character not owned")
        self._connection.execute(
            _sql("characterinventorytransaction_replace_formation_01"), (user_id, table_id)
        )
        self._connection.execute(
            _sql("characterinventorytransaction_replace_formation_02"),
            (user_id, table_id),
        )
        for position, slot in enumerate(slots):
            self._connection.execute(
                _sql("characterinventorytransaction_replace_formation_03"),
                (user_id, table_id, position, None if slot is None else slot["id"],
                 None if slot is None else slot["sn"]),
            )

    def formation_exists(self, user_id, table_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_formation_exists_01"),
            (user_id, table_id),
        ).fetchone() is not None

    def select_formation(self, user_id, table_id):
        if not self.formation_exists(user_id, table_id):
            raise sqlite3.IntegrityError("formation not found")
        self._connection.execute(
            _sql("characterinventorytransaction_select_formation_01"),
            (user_id, table_id),
        )

    def formation_data(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_formation_data_01"), (user_id,)
        ).fetchall()


@contextmanager
def character_inventory_transaction(path, *, write=False, snapshot=False, auto_commit=False):
    with connect(path) as connection:
        if write:
            connection.execute(_sql("create_account_session_01"))
        elif snapshot:
            connection.execute(_sql("inventory_transaction_01"))
        if auto_commit:
            with connection:
                yield CharacterInventoryTransaction(connection)
        else:
            yield CharacterInventoryTransaction(connection)


TUTORIAL_CLEAR = 9


def initialize_saves(db):
    with connect(db) as connection:
        connection.execute(
            _sql("initialize_saves_01")
        )
        connection.execute(
            _sql("initialize_saves_02")
        )
        connection.execute(
            _sql("initialize_saves_03")
        )
        connection.execute(
            _sql("initialize_saves_04")
        )
        connection.execute(
            _sql("initialize_saves_05")
        )
        connection.execute(
            _sql("initialize_saves_06")
        )
        connection.execute(
            _sql("initialize_saves_07")
        )
        connection.execute(
            _sql("initialize_saves_08")
        )
        connection.execute(
            _sql("initialize_saves_09")
        )
        connection.execute(
            _sql("initialize_saves_10")
        )
        connection.commit()


def tutorial_pending(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("tutorial_pending_01"), (user_id,)
        ).fetchone() is not None


def is_tutorial_complete(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("is_tutorial_complete_01"), (user_id,)
        ).fetchone() is not None


def tutorial_progress(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_progress_01"), (user_id,)
        ).fetchone()
        if row is not None:
            return row[0]
        completed = connection.execute(
            _sql("is_tutorial_complete_01"), (user_id,)
        ).fetchone()
        return TUTORIAL_CLEAR if completed else 0


def update_tutorial_progress(db, user_id, progress):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        row = connection.execute(
            _sql("update_tutorial_progress_01"),
            (user_id,),
        ).fetchone()
        if row is None:
            return progress == TUTORIAL_CLEAR and connection.execute(
                _sql("is_tutorial_complete_01"), (user_id,)
            ).fetchone() is not None
        if progress < row[0]:
            return False
        if progress == TUTORIAL_CLEAR:
            connection.execute(
                _sql("update_tutorial_progress_02"), (user_id,)
            )
            connection.execute(
                _sql("update_tutorial_progress_03"), (user_id,)
            )
        else:
            connection.execute(
                _sql("update_tutorial_progress_04"),
                (progress, user_id),
            )
        connection.commit()
        return True


def tutorial_topics(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_topics_01"), (user_id,)
        ).fetchone()
        return None if row is None else row[0]


def update_tutorial_topics(db, user_id, seen):
    with connect(db) as connection:
        connection.execute(
            _sql("update_tutorial_topics_01"),
            (seen, user_id),
        )
        changed = connection.total_changes > 0
        connection.commit()
        return changed


def mark_tutorial_complete(db, user_id):
    """将待教程存档原子切换为完成状态，允许重复提交。"""
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        if connection.execute(
            _sql("is_tutorial_complete_01"), (user_id,)
        ).fetchone():
            return True
        row = connection.execute(
            _sql("mark_tutorial_complete_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            _sql("update_tutorial_progress_02"), (user_id,))
        connection.execute(
            _sql("update_tutorial_progress_03"), (user_id,))
        connection.commit()
        return True


def tutorial_character(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_character_01"), (user_id,)
        ).fetchone()
    return row[0] if row else None


def supported_character(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("supported_character_01"),
            (user_id,)
        ).fetchone()
    return row[0] if row else None


def items(db, user_id):
    with connect(db) as connection:
        rows = connection.execute(
            _sql("items_01"),
            (user_id,)
        ).fetchall()
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]


def put_item(db, user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("put_item_01"),
            (user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id),
        )
        connection.commit()


def set_item_quantity(db, user_id, item_id, num):
    with connect(db) as connection:
        connection.execute(
            _sql("set_item_quantity_01"),
            (num, user_id, item_id),
        )
        connection.commit()


def mission_battle_parameters(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("mission_battle_parameters_01"), (user_id,)
        ).fetchone()
        return None if row is None else row[0]


def played_story_events(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("played_story_events_01"),
            (user_id,)
        ).fetchall()


def item_parameters(db, user_id, item_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("item_parameters_01"),
            (item_id, user_id)
        ).fetchone()


def unopened_mail_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("mailtransaction_unread_count_01"), (user_id,)
        ).fetchone()
    return row[0] if row is not None else None


def tutorial_bp(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_bp_01"),
            (user_id,)
        ).fetchone()
    return row[0] if row is not None else None


def set_tutorial_bp(db, user_id, remaining, consumed):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("set_tutorial_bp_01"),
            (user_id, remaining, consumed),
        )
        connection.commit()


def consume_tutorial_bp(db, user_id):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        row = connection.execute(
            _sql("consume_tutorial_bp_01"), (user_id,)
        ).fetchone()
        if row is None or (row[0] < 1 and not row[1]):
            return False
        if not row[1]:
            connection.execute(
                _sql("consume_tutorial_bp_02"), (user_id,)
            )
        connection.commit()
        return True


def record_tutorial_boss_result(db, user_id, damage, rate):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        row = connection.execute(
            _sql("record_tutorial_boss_result_01"), (user_id,)
        ).fetchone()
        if row is None or not row[4]:
            return None
        if row[0] is not None:
            return row[2] if row[0] == damage and row[1] == rate else None
        connection.execute(
            _sql("record_tutorial_boss_result_02"),
            (user_id, damage, rate, row[3])
        )
        connection.commit()
        return row[3]


def record_tutorial_mission_battle(db, user_id, parameters):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        row = connection.execute(
            _sql("record_tutorial_mission_battle_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        if row[0] is not None:
            return row[0] == parameters
        connection.execute(
            _sql("record_tutorial_mission_battle_02"),
            (user_id, parameters)
        )
        connection.commit()
        return True


def record_story_played(db, user_id, adv_part_id, event_type):
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        row = connection.execute(
            _sql("mark_tutorial_complete_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            _sql("record_story_played_01"),
            (user_id, adv_part_id, event_type)
        )
        connection.commit()
        return True


def create_save(db, user_id, character_id):
    with connect(db) as connection:
        created = connection.execute(
            _sql("create_save_01"), (user_id, character_id)
        )
        if created.rowcount:
            connection.execute(
                _sql("create_save_02"), (user_id,)
            )
        connection.commit()


def delete_save(db, user_id):
    tables = (
        "mail_rewards", "player_mail", "character_formation_slots", "character_formation_tables",
        "character_formation", "character_inventory_initializations", "character_instances",
        "player_preferences", "player_wallets", "player_recovery", "gacha_draws",
        "evolution_items", "story_gift_claims", "restaurant_state", "tutorial_pending",
        "tutorial_completed", "tutorial_topics", "story_played", "player_items", "tutorial_bp",
        "tutorial_boss_results", "tutorial_mission_battles",
    )
    with connect(db) as connection:
        connection.execute(_sql("create_account_session_01"))
        existing = {row[0] for row in connection.execute(
            _sql("delete_save_01")
        )}
        for table in tables:
            if table in existing:
                connection.execute(_sql("delete_save_" + table), (user_id,))
        deleted = connection.execute(_sql("delete_save_02"), (user_id,)).rowcount
        connection.commit()
        return deleted == 1


def save_exists(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("_require_save_01"), (user_id,)
        ).fetchone() is not None
