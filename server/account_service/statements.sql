-- name: _require_save_01
SELECT 1 FROM player_saves WHERE user_id = ?

-- name: initialize_accounts_01
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash BLOB PRIMARY KEY,
    account_id INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

-- name: create_account_01
INSERT INTO accounts (username, salt, password_hash) VALUES (?, ?, ?)

-- name: account_credentials_01
SELECT id, salt, password_hash FROM accounts WHERE username = ?

-- name: create_account_session_01
BEGIN IMMEDIATE

-- name: create_account_session_02
SELECT 1 FROM accounts WHERE id = ?

-- name: create_account_session_03
DELETE FROM sessions WHERE expires_at <= ?

-- name: create_account_session_04
INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)

-- name: find_account_session_01
SELECT accounts.id, accounts.username FROM sessions JOIN accounts ON accounts.id = sessions.account_id WHERE sessions.token_hash = ? AND sessions.expires_at > ?

-- name: revoke_account_session_01
DELETE FROM sessions WHERE token_hash = ? AND expires_at > ?

-- name: initialize_preferences_01
CREATE TABLE IF NOT EXISTS player_preferences (user_id TEXT PRIMARY KEY, awake_picture INTEGER NOT NULL DEFAULT 0, rem_gacha INTEGER NOT NULL DEFAULT 0, rem_gacha_10 INTEGER NOT NULL DEFAULT 0, rem_gacha_boss INTEGER NOT NULL DEFAULT 0, rem_battle INTEGER NOT NULL DEFAULT 0, rem_friend INTEGER NOT NULL DEFAULT 0, rem_help INTEGER NOT NULL DEFAULT 0, rem_evo INTEGER NOT NULL DEFAULT 0)

-- name: read_preferences_01
SELECT COALESCE(p.awake_picture, 0), COALESCE(p.rem_gacha, 0), COALESCE(p.rem_gacha_10, 0), COALESCE(p.rem_gacha_boss, 0), COALESCE(p.rem_battle, 0), COALESCE(p.rem_friend, 0), COALESCE(p.rem_help, 0), COALESCE(p.rem_evo, 0) FROM player_saves s LEFT JOIN player_preferences p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: update_picture_preference_01
INSERT INTO player_preferences (user_id, awake_picture) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET awake_picture = excluded.awake_picture

-- name: update_remote_preferences_01
INSERT INTO player_preferences (user_id, rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET rem_gacha = excluded.rem_gacha, rem_gacha_10 = excluded.rem_gacha_10, rem_gacha_boss = excluded.rem_gacha_boss, rem_battle = excluded.rem_battle, rem_friend = excluded.rem_friend, rem_help = excluded.rem_help, rem_evo = excluded.rem_evo

-- name: initialize_wallets_01
CREATE TABLE IF NOT EXISTS player_wallets (user_id TEXT PRIMARY KEY, money INTEGER NOT NULL CHECK(typeof(money) = 'integer' AND money BETWEEN 0 AND 2147483647), anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647))

-- name: read_wallet_balance_01
SELECT COALESCE(w.money, 0), COALESCE(w.anitama, 0) FROM player_saves s LEFT JOIN player_wallets w ON w.user_id = s.user_id WHERE s.user_id = ?

-- name: initialize_device_identities_01
CREATE TABLE IF NOT EXISTS device_identities (user_id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (user_id <= 2147483647), token_hash BLOB NOT NULL UNIQUE, device_hash BLOB NOT NULL);CREATE TABLE IF NOT EXISTS device_sessions (user_id INTEGER PRIMARY KEY, session_hash BLOB NOT NULL UNIQUE);

-- name: create_device_identity_01
INSERT INTO device_identities (token_hash, device_hash) VALUES (?, ?)

-- name: deviceidentitytransaction_device_hash_01
SELECT device_hash FROM device_identities WHERE user_id = ? AND token_hash = ?

-- name: deviceidentitytransaction_session_hash_01
SELECT session_hash FROM device_sessions WHERE user_id = ?

-- name: deviceidentitytransaction_save_session_01
SELECT 1 FROM device_identities WHERE user_id = ?

-- name: deviceidentitytransaction_save_session_02
INSERT INTO device_sessions (user_id, session_hash) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET session_hash = excluded.session_hash

-- name: deviceidentitytransaction_revoke_session_01
DELETE FROM device_sessions WHERE user_id = ?

-- name: initialize_game_state_01
CREATE TABLE IF NOT EXISTS game_profiles (
    account_id INTEGER PRIMARY KEY,
    team TEXT NOT NULL,
    unlocked_stages TEXT NOT NULL,
    cleared_stages TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS game_battles (
    id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    stage_id TEXT NOT NULL,
    outcome TEXT,
    response TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_battle
    ON game_battles(account_id) WHERE outcome IS NULL;

-- name: gamestatetransaction_open_profile_01
INSERT OR IGNORE INTO game_profiles VALUES (?, ?, ?, ?)

-- name: gamestatetransaction_open_profile_02
SELECT team, unlocked_stages, cleared_stages FROM game_profiles WHERE account_id = ?

-- name: gamestatetransaction_active_battle_01
SELECT id, stage_id FROM game_battles WHERE account_id = ? AND outcome IS NULL

-- name: gamestatetransaction_update_team_01
UPDATE game_profiles SET team = ? WHERE account_id = ?

-- name: gamestatetransaction_create_battle_01
INSERT INTO game_battles (id, account_id, stage_id) VALUES (?, ?, ?)

-- name: gamestatetransaction_battle_result_01
SELECT stage_id, outcome, response FROM game_battles WHERE id = ? AND account_id = ?

-- name: gamestatetransaction_update_progress_01
UPDATE game_profiles SET unlocked_stages = ?, cleared_stages = ? WHERE account_id = ?

-- name: gamestatetransaction_complete_battle_01
UPDATE game_battles SET outcome = ?, response = ? WHERE id = ?

-- name: initialize_recovery_01
CREATE TABLE IF NOT EXISTS player_recovery (user_id TEXT PRIMARY KEY, stamina INTEGER NOT NULL CHECK(stamina >= 0), stamina_anchor INTEGER NOT NULL, bp INTEGER NOT NULL CHECK(bp >= 0), bp_anchor INTEGER NOT NULL, stamina_max INTEGER NOT NULL, stamina_interval INTEGER NOT NULL, bp_max INTEGER NOT NULL, bp_interval INTEGER NOT NULL)

-- name: recoverytransaction_initial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s JOIN tutorial_completed t ON t.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: recoverytransaction_read_01
SELECT stamina, stamina_anchor, bp, bp_anchor, stamina_max, stamina_interval, bp_max, bp_interval FROM player_recovery WHERE user_id = ?

-- name: recoverytransaction_save_01
INSERT INTO player_recovery VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET stamina=excluded.stamina, stamina_anchor=excluded.stamina_anchor, bp=excluded.bp, bp_anchor=excluded.bp_anchor

-- name: initialize_gacha_01
CREATE TABLE IF NOT EXISTS gacha_draws (id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, request_id TEXT, count INTEGER NOT NULL, result TEXT NOT NULL, UNIQUE(user_id, request_id))

-- name: _starter_character_01
SELECT character_id FROM player_saves WHERE user_id = ?

-- name: _add_character_01
INSERT INTO character_instances (user_id, char_id, serial_no, data) VALUES (?, ?, ?, ?)

-- name: gachatransaction_previous_draw_01
SELECT count, result FROM gacha_draws WHERE user_id = ? AND request_id = ?

-- name: gachatransaction_first_owned_character_01
SELECT serial_no, data FROM character_instances WHERE user_id = ? AND char_id = ? ORDER BY serial_no LIMIT 1

-- name: gachatransaction_inventory_capacity_01
SELECT COUNT(*), MAX(CASE WHEN char_id = ? THEN serial_no END) FROM character_instances WHERE user_id = ?

-- name: gachatransaction_record_draw_01
INSERT INTO gacha_draws (user_id, request_id, count, result) VALUES (?, ?, ?, ?)

-- name: initialize_evolution_inventory_01
CREATE TABLE IF NOT EXISTS evolution_items (user_id TEXT NOT NULL, evo_item_id INTEGER NOT NULL CHECK(typeof(evo_item_id) = 'integer' AND evo_item_id BETWEEN 0 AND 2147483647), evo_item_num INTEGER NOT NULL CHECK(typeof(evo_item_num) = 'integer' AND evo_item_num BETWEEN 0 AND 2147483647), entry_date INTEGER NOT NULL CHECK(typeof(entry_date) = 'integer' AND entry_date BETWEEN -2147483648 AND 2147483647), ctgry_id INTEGER NOT NULL CHECK(typeof(ctgry_id) = 'integer' AND ctgry_id BETWEEN -2147483648 AND 2147483647), icon_id INTEGER NOT NULL CHECK(typeof(icon_id) = 'integer' AND icon_id BETWEEN -2147483648 AND 2147483647), price INTEGER NOT NULL CHECK(typeof(price) = 'integer' AND price BETWEEN 0 AND 2147483647), anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647), evolveitem_name TEXT NOT NULL CHECK(typeof(evolveitem_name) = 'text'), evolveitem_message TEXT NOT NULL CHECK(typeof(evolveitem_message) = 'text'), got_flag INTEGER NOT NULL CHECK(typeof(got_flag) = 'integer' AND got_flag IN (0, 1)), PRIMARY KEY(user_id, evo_item_id))

-- name: initialize_story_gifts_01
CREATE TABLE IF NOT EXISTS story_gift_claims (user_id TEXT NOT NULL, adv_part_id INTEGER NOT NULL, event_type INTEGER NOT NULL, gift_id INTEGER NOT NULL, gift_hash TEXT NOT NULL, PRIMARY KEY(user_id, adv_part_id, event_type, gift_id))

-- name: inventorytransaction_evolution_items_01
SELECT evo_item_id, evo_item_num, entry_date, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message, got_flag FROM evolution_items WHERE user_id = ? ORDER BY evo_item_id

-- name: inventorytransaction_evolution_item_sale_data_01
SELECT evo_item_num, price, anitama FROM evolution_items WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_ensure_wallet_01
INSERT OR IGNORE INTO player_wallets (user_id, money, anitama) VALUES (?, 0, 0)

-- name: inventorytransaction_wallet_balance_01
SELECT money, anitama FROM player_wallets WHERE user_id = ?

-- name: inventorytransaction_create_wallet_01
INSERT INTO player_wallets (user_id, money, anitama) VALUES (?, ?, ?)

-- name: inventorytransaction_deduct_evolution_items_01
UPDATE evolution_items SET evo_item_num = evo_item_num - ? WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_update_wallet_balance_01
UPDATE player_wallets SET money = ?, anitama = ? WHERE user_id = ?

-- name: inventorytransaction_remove_wallet_01
DELETE FROM player_wallets WHERE user_id = ?

-- name: inventorytransaction_story_gift_claims_01
SELECT gift_id, gift_hash FROM story_gift_claims WHERE user_id = ? AND adv_part_id = ? AND event_type = ?

-- name: inventorytransaction_story_gift_claim_01
SELECT gift_hash FROM story_gift_claims WHERE user_id = ? AND adv_part_id = ? AND event_type = ? AND gift_id = ?

-- name: inventorytransaction_evolution_item_details_01
SELECT evo_item_num, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message FROM evolution_items WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_set_gift_item_count_01
UPDATE evolution_items SET evo_item_num = ?, got_flag = 1 WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_add_gift_item_01
INSERT INTO evolution_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)

-- name: inventorytransaction_record_story_gift_claim_01
INSERT INTO story_gift_claims VALUES (?, ?, ?, ?, ?)

-- name: inventory_transaction_01
BEGIN

-- name: initialize_mail_rewards_01
CREATE TABLE IF NOT EXISTS mail_rewards (user_id TEXT NOT NULL, uid TEXT NOT NULL, money INTEGER NOT NULL CHECK(typeof(money) = 'integer' AND money BETWEEN 0 AND 2147483647), anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647), claimed INTEGER NOT NULL CHECK(claimed IN (0, 1)), PRIMARY KEY (user_id, uid))

-- name: mailtransaction_delivered_mail_01
SELECT m.subject, m.body, m.received_at, m.is_html, r.money, r.anitama FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid WHERE m.user_id = ? AND m.uid = ?

-- name: mailtransaction_deliver_mail_01
INSERT INTO player_mail (user_id, uid, subject, body, received_at, is_html, opened) VALUES (?, ?, ?, ?, ?, ?, 0)

-- name: mailtransaction_add_mail_reward_01
SELECT 1 FROM player_mail WHERE user_id = ? AND uid = ?

-- name: mailtransaction_add_mail_reward_02
INSERT INTO mail_rewards (user_id, uid, money, anitama, claimed) VALUES (?, ?, ?, ?, 0)

-- name: mailtransaction_mark_rewards_claimed_01
UPDATE mail_rewards SET claimed = 1 WHERE user_id = ? AND uid = ?

-- name: mailtransaction_unread_count_01
SELECT count(m.uid) FROM player_saves s LEFT JOIN player_mail m ON m.user_id = s.user_id AND m.opened = 0 WHERE s.user_id = ? GROUP BY s.user_id

-- name: mailtransaction_mail_counts_01
SELECT count(*), count(CASE WHEN opened = 0 THEN 1 END) FROM player_mail WHERE user_id = ?

-- name: mailtransaction_mail_page_01
SELECT opened, received_at, subject, uid FROM player_mail WHERE user_id = ? ORDER BY received_at DESC, uid DESC LIMIT ? OFFSET ?

-- name: mailtransaction_mail_content_01
SELECT subject, body, is_html FROM player_mail WHERE user_id = ? AND uid = ?

-- name: mailtransaction_mark_mail_opened_01
UPDATE player_mail SET opened = 1 WHERE user_id = ? AND uid = ?

-- name: mailtransaction_mark_all_mail_opened_01
UPDATE player_mail SET opened = 1 WHERE user_id = ? AND opened = 0

-- name: initialize_restaurant_01
CREATE TABLE IF NOT EXISTS restaurant_state (
    user_id TEXT PRIMARY KEY,
    manpuku_rate REAL NOT NULL DEFAULT 0
        CHECK(typeof(manpuku_rate) IN ('integer', 'real') AND manpuku_rate BETWEEN 0 AND 1),
    last_home_at TEXT,
    last_exit_at TEXT,
    realtime_countdown_end INTEGER NOT NULL DEFAULT 0
        CHECK(realtime_countdown_end IN (0, 1))
);

-- name: restauranttransaction_state_01
SELECT manpuku_rate, last_home_at, last_exit_at, realtime_countdown_end FROM restaurant_state WHERE user_id = ?

-- name: restauranttransaction_restaurant_details_01
SELECT s.character_id, COALESCE(r.manpuku_rate, 0) FROM player_saves s LEFT JOIN restaurant_state r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: restauranttransaction_restaurant_fullness_01
SELECT COALESCE(r.manpuku_rate, 0) FROM player_saves s LEFT JOIN restaurant_state r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: restauranttransaction_spend_money_01
UPDATE player_wallets SET money = money - ? WHERE user_id = ? AND money >= ?

-- name: restauranttransaction_consume_item_01
UPDATE player_items SET num = num - 1 WHERE user_id = ? AND item_id = ? AND num >= 1

-- name: restauranttransaction_update_restaurant_fullness_01
INSERT INTO restaurant_state (user_id, manpuku_rate) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET manpuku_rate = excluded.manpuku_rate

-- name: restauranttransaction_record_restaurant_home_01
INSERT INTO restaurant_state (user_id, last_home_at, realtime_countdown_end) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET last_home_at = excluded.last_home_at, realtime_countdown_end = excluded.realtime_countdown_end

-- name: restauranttransaction_record_restaurant_home_02
SELECT manpuku_rate FROM restaurant_state WHERE user_id = ?

-- name: restauranttransaction_record_restaurant_exit_01
INSERT INTO restaurant_state (user_id, last_exit_at) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET last_exit_at = excluded.last_exit_at

-- name: initialize_character_inventory_01
CREATE TABLE IF NOT EXISTS character_instances (
    user_id TEXT NOT NULL,
    char_id INTEGER NOT NULL CHECK(typeof(char_id) = 'integer' AND char_id BETWEEN 0 AND 2147483647),
    serial_no INTEGER NOT NULL CHECK(typeof(serial_no) = 'integer' AND serial_no BETWEEN 0 AND 2147483647),
    data TEXT NOT NULL,
    PRIMARY KEY (user_id, char_id, serial_no)
);
CREATE TABLE IF NOT EXISTS character_inventory_initializations (
    user_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS character_formation (
    user_id TEXT PRIMARY KEY,
    equip_tbl_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS character_formation_tables (
    user_id TEXT NOT NULL,
    tbl_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, tbl_id)
);
CREATE TABLE IF NOT EXISTS character_formation_slots (
    user_id TEXT NOT NULL,
    tbl_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    char_id INTEGER,
    serial_no INTEGER,
    PRIMARY KEY (user_id, tbl_id, position),
    CHECK ((char_id IS NULL AND serial_no IS NULL) OR
           (char_id IS NOT NULL AND serial_no IS NOT NULL))
);

-- name: characterinventorytransaction_starter_inventory_initialized_01
SELECT 1 FROM character_inventory_initializations WHERE user_id = ?

-- name: characterinventorytransaction_initialize_starter_formation_01
INSERT INTO character_formation_tables VALUES (?, 0)

-- name: characterinventorytransaction_initialize_starter_formation_02
INSERT INTO character_formation_slots VALUES (?, 0, 0, ?, ?)

-- name: characterinventorytransaction_initialize_starter_formation_03
INSERT INTO character_formation_slots VALUES (?, 0, ?, NULL, NULL)

-- name: characterinventorytransaction_initialize_starter_formation_04
INSERT INTO character_formation VALUES (?, 0)

-- name: characterinventorytransaction_initialize_starter_formation_05
INSERT INTO character_inventory_initializations VALUES (?)

-- name: characterinventorytransaction_character_stock_01
SELECT data FROM character_instances WHERE user_id = ? ORDER BY char_id, serial_no

-- name: characterinventorytransaction_character_count_01
SELECT COUNT(*) FROM character_instances WHERE user_id = ?

-- name: characterinventorytransaction_selected_formation_01
SELECT equip_tbl_id FROM character_formation WHERE user_id = ?

-- name: characterinventorytransaction_owns_character_01
SELECT 1 FROM character_instances WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: characterinventorytransaction_replace_formation_01
INSERT OR IGNORE INTO character_formation_tables VALUES (?, ?)

-- name: characterinventorytransaction_replace_formation_02
DELETE FROM character_formation_slots WHERE user_id = ? AND tbl_id = ?

-- name: characterinventorytransaction_replace_formation_03
INSERT INTO character_formation_slots VALUES (?, ?, ?, ?, ?)

-- name: characterinventorytransaction_formation_exists_01
SELECT 1 FROM character_formation_tables WHERE user_id = ? AND tbl_id = ?

-- name: characterinventorytransaction_select_formation_01
INSERT INTO character_formation VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET equip_tbl_id = excluded.equip_tbl_id

-- name: characterinventorytransaction_formation_data_01
SELECT t.tbl_id, s.position, c.data FROM character_formation_tables t LEFT JOIN character_formation_slots s ON s.user_id = t.user_id AND s.tbl_id = t.tbl_id LEFT JOIN character_instances c ON c.user_id = s.user_id AND c.char_id = s.char_id AND c.serial_no = s.serial_no WHERE t.user_id = ? ORDER BY t.tbl_id, s.position

-- name: initialize_saves_01
CREATE TABLE IF NOT EXISTS player_saves (user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)

-- name: initialize_saves_02
CREATE TABLE IF NOT EXISTS tutorial_pending (user_id TEXT PRIMARY KEY, progress INTEGER NOT NULL DEFAULT 0)

-- name: initialize_saves_03
CREATE TABLE IF NOT EXISTS tutorial_completed (user_id TEXT PRIMARY KEY)

-- name: initialize_saves_04
CREATE TABLE IF NOT EXISTS tutorial_topics (user_id TEXT PRIMARY KEY, seen INTEGER NOT NULL CHECK(seen BETWEEN 0 AND 4294967295))

-- name: initialize_saves_05
CREATE TABLE IF NOT EXISTS story_played (user_id TEXT NOT NULL, adv_part_id INTEGER NOT NULL, event_type INTEGER NOT NULL, PRIMARY KEY (user_id, adv_part_id, event_type))

-- name: initialize_saves_06
CREATE TABLE IF NOT EXISTS player_items (user_id TEXT NOT NULL, item_id INTEGER NOT NULL CHECK(typeof(item_id) = 'integer' AND item_id BETWEEN -2147483648 AND 2147483647), num INTEGER NOT NULL CHECK(typeof(num) = 'integer' AND num BETWEEN 0 AND 2147483647), use_item_id INTEGER NOT NULL CHECK(typeof(use_item_id) = 'integer' AND use_item_id BETWEEN -2147483648 AND 2147483647), name TEXT NOT NULL CHECK(typeof(name) = 'text'), txt TEXT NOT NULL CHECK(typeof(txt) = 'text'), ctgry_id INTEGER NOT NULL CHECK(typeof(ctgry_id) = 'integer' AND ctgry_id BETWEEN -2147483648 AND 2147483647), icon_id INTEGER NOT NULL CHECK(typeof(icon_id) = 'integer' AND icon_id BETWEEN -2147483648 AND 2147483647), PRIMARY KEY (user_id, item_id))

-- name: initialize_saves_07
CREATE TABLE IF NOT EXISTS tutorial_bp (user_id TEXT PRIMARY KEY, remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 1), consumed INTEGER NOT NULL CHECK(consumed IN (0, 1)))

-- name: initialize_saves_08
CREATE TABLE IF NOT EXISTS tutorial_boss_results (user_id TEXT PRIMARY KEY, damage INTEGER NOT NULL CHECK(damage >= 0), medal_boost_rate REAL NOT NULL, remaining_bp INTEGER NOT NULL CHECK(remaining_bp BETWEEN 0 AND 1))

-- name: initialize_saves_09
CREATE TABLE IF NOT EXISTS player_mail (user_id TEXT NOT NULL, uid TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, received_at TEXT NOT NULL, is_html INTEGER NOT NULL CHECK(is_html IN (0, 1)), opened INTEGER NOT NULL CHECK(opened IN (0, 1)), PRIMARY KEY (user_id, uid))

-- name: initialize_saves_10
CREATE TABLE IF NOT EXISTS tutorial_mission_battles (user_id TEXT PRIMARY KEY, parameters TEXT NOT NULL)

-- name: tutorial_pending_01
SELECT 1 FROM tutorial_pending WHERE user_id = ?

-- name: is_tutorial_complete_01
SELECT 1 FROM tutorial_completed WHERE user_id = ?

-- name: tutorial_progress_01
SELECT progress FROM tutorial_pending WHERE user_id = ?

-- name: update_tutorial_progress_01
SELECT p.progress FROM tutorial_pending p JOIN player_saves s ON s.user_id = p.user_id WHERE p.user_id = ?

-- name: update_tutorial_progress_02
INSERT INTO tutorial_completed (user_id) VALUES (?)

-- name: update_tutorial_progress_03
DELETE FROM tutorial_pending WHERE user_id = ?

-- name: update_tutorial_progress_04
UPDATE tutorial_pending SET progress = ? WHERE user_id = ?

-- name: tutorial_topics_01
SELECT COALESCE(t.seen, 0) FROM player_saves s LEFT JOIN tutorial_topics t ON t.user_id = s.user_id WHERE s.user_id = ?

-- name: update_tutorial_topics_01
INSERT INTO tutorial_topics (user_id, seen) SELECT user_id, ? FROM player_saves WHERE user_id = ? ON CONFLICT(user_id) DO UPDATE SET seen = seen | excluded.seen

-- name: mark_tutorial_complete_01
SELECT 1 FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: tutorial_character_01
SELECT s.character_id FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: supported_character_01
SELECT s.character_id FROM player_saves s WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_pending p WHERE p.user_id = s.user_id) OR EXISTS (SELECT 1 FROM tutorial_completed c WHERE c.user_id = s.user_id))

-- name: items_01
SELECT i.item_id, i.num, i.use_item_id, i.name, i.txt, i.ctgry_id, i.icon_id FROM player_saves s LEFT JOIN player_items i ON i.user_id = s.user_id WHERE s.user_id = ? ORDER BY i.item_id

-- name: put_item_01
INSERT INTO player_items (user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, item_id) DO UPDATE SET num=excluded.num, use_item_id=excluded.use_item_id, name=excluded.name, txt=excluded.txt, ctgry_id=excluded.ctgry_id, icon_id=excluded.icon_id

-- name: set_item_quantity_01
UPDATE player_items SET num = ? WHERE user_id = ? AND item_id = ?

-- name: mission_battle_parameters_01
SELECT parameters FROM tutorial_mission_battles WHERE user_id = ?

-- name: played_story_events_01
SELECT adv_part_id, event_type FROM story_played WHERE user_id = ? ORDER BY event_type

-- name: item_parameters_01
SELECT i.use_item_id, i.name, i.txt, i.ctgry_id, i.icon_id FROM player_saves s LEFT JOIN player_items i ON i.user_id = s.user_id AND i.item_id = ? WHERE s.user_id = ?

-- name: tutorial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_pending p WHERE p.user_id = s.user_id) OR EXISTS (SELECT 1 FROM tutorial_completed c WHERE c.user_id = s.user_id))

-- name: set_tutorial_bp_01
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET remaining = excluded.remaining, consumed = excluded.consumed

-- name: consume_tutorial_bp_01
SELECT COALESCE(b.remaining, 1), COALESCE(b.consumed, 0) FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: consume_tutorial_bp_02
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, 0, 1) ON CONFLICT(user_id) DO UPDATE SET remaining = 0, consumed = 1

-- name: record_tutorial_boss_result_01
SELECT r.damage, r.medal_boost_rate, r.remaining_bp, b.remaining, b.consumed FROM tutorial_pending p JOIN player_saves s ON s.user_id = p.user_id JOIN tutorial_bp b ON b.user_id = s.user_id LEFT JOIN tutorial_boss_results r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: record_tutorial_boss_result_02
INSERT INTO tutorial_boss_results (user_id, damage, medal_boost_rate, remaining_bp) VALUES (?, ?, ?, ?)

-- name: record_tutorial_mission_battle_01
SELECT m.parameters FROM tutorial_pending p JOIN tutorial_boss_results b ON b.user_id = p.user_id LEFT JOIN tutorial_mission_battles m ON m.user_id = p.user_id WHERE p.user_id = ?

-- name: record_tutorial_mission_battle_02
INSERT INTO tutorial_mission_battles (user_id, parameters) VALUES (?, ?)

-- name: record_story_played_01
INSERT INTO story_played (user_id, adv_part_id, event_type) VALUES (?, ?, ?) ON CONFLICT (user_id, adv_part_id, event_type) DO NOTHING

-- name: create_save_01
INSERT INTO player_saves (user_id, character_id) VALUES (?, ?) ON CONFLICT(user_id) DO NOTHING

-- name: create_save_02
INSERT INTO tutorial_pending (user_id) VALUES (?)

-- name: delete_save_01
SELECT name FROM sqlite_master WHERE type = 'table'

-- name: delete_save_02
DELETE FROM player_saves WHERE user_id = ?

-- name: unclaimed_rewards_one
SELECT r.uid, r.money, r.anitama FROM mail_rewards r WHERE r.user_id = ? AND r.claimed = 0 AND r.uid = ?

-- name: unclaimed_rewards_all
SELECT r.uid, r.money, r.anitama FROM mail_rewards r WHERE r.user_id = ? AND r.claimed = 0

-- name: has_inventory_character_instances
SELECT 1 FROM character_instances WHERE user_id = ? LIMIT 1

-- name: has_inventory_character_formation
SELECT 1 FROM character_formation WHERE user_id = ? LIMIT 1

-- name: has_inventory_character_formation_tables
SELECT 1 FROM character_formation_tables WHERE user_id = ? LIMIT 1

-- name: delete_save_mail_rewards
DELETE FROM mail_rewards WHERE user_id = ?

-- name: delete_save_player_mail
DELETE FROM player_mail WHERE user_id = ?

-- name: delete_save_character_formation_slots
DELETE FROM character_formation_slots WHERE user_id = ?

-- name: delete_save_character_formation_tables
DELETE FROM character_formation_tables WHERE user_id = ?

-- name: delete_save_character_formation
DELETE FROM character_formation WHERE user_id = ?

-- name: delete_save_character_inventory_initializations
DELETE FROM character_inventory_initializations WHERE user_id = ?

-- name: delete_save_character_instances
DELETE FROM character_instances WHERE user_id = ?

-- name: delete_save_player_preferences
DELETE FROM player_preferences WHERE user_id = ?

-- name: delete_save_player_wallets
DELETE FROM player_wallets WHERE user_id = ?

-- name: delete_save_player_recovery
DELETE FROM player_recovery WHERE user_id = ?

-- name: delete_save_gacha_draws
DELETE FROM gacha_draws WHERE user_id = ?

-- name: delete_save_evolution_items
DELETE FROM evolution_items WHERE user_id = ?

-- name: delete_save_story_gift_claims
DELETE FROM story_gift_claims WHERE user_id = ?

-- name: delete_save_restaurant_state
DELETE FROM restaurant_state WHERE user_id = ?

-- name: delete_save_tutorial_pending
DELETE FROM tutorial_pending WHERE user_id = ?

-- name: delete_save_tutorial_completed
DELETE FROM tutorial_completed WHERE user_id = ?

-- name: delete_save_tutorial_topics
DELETE FROM tutorial_topics WHERE user_id = ?

-- name: delete_save_story_played
DELETE FROM story_played WHERE user_id = ?

-- name: delete_save_player_items
DELETE FROM player_items WHERE user_id = ?

-- name: delete_save_tutorial_bp
DELETE FROM tutorial_bp WHERE user_id = ?

-- name: delete_save_tutorial_boss_results
DELETE FROM tutorial_boss_results WHERE user_id = ?

-- name: delete_save_tutorial_mission_battles
DELETE FROM tutorial_mission_battles WHERE user_id = ?
