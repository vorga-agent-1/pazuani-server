import hashlib
import hmac
import secrets

import database
import server_clock


ITERATIONS = 600_000
SESSION_SECONDS = 24 * 60 * 60


def initialize_db(db):
    database.initialize_accounts(db)


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def register(db, username, password):
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    account_id = database.create_account(db, username, salt, digest)
    return {"account_id": account_id, "username": username}


def authenticate(db, username, password):
    row = database.account_credentials(db, username)
    # 未知用户也执行同等成本的密码派生。
    salt = row[1] if row else bytes(16)
    digest = password_hash(password, salt)
    if not hmac.compare_digest(digest, row[2] if row else bytes(32)) or row is None:
        return None
    token = secrets.token_urlsafe(32)
    now = server_clock.unix_seconds()
    database.create_account_session(
        db, hashlib.sha256(token.encode("ascii")).digest(), row[0],
        server_clock.unix_seconds() + SESSION_SECONDS, now,
    )
    return {"account_id": row[0], "username": username, "token": token}


def find_session(db, token_hash):
    row = database.find_account_session(db, token_hash, server_clock.unix_seconds())
    return None if row is None else {"account_id": row[0], "username": row[1]}


def revoke_session(db, token_hash):
    return database.revoke_account_session(db, token_hash, server_clock.unix_seconds())
