"""基于设备凭据的身份与会话。"""

import hashlib
import hmac
import re
import secrets

import database


USER_ID = re.compile(r"[1-9][0-9]{0,9}\Z", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)


def initialize_db(db):
    database.initialize_device_identities(db)


def device_hash(device_id):
    if not isinstance(device_id, str) or not device_id.isprintable():
        raise ValueError("invalid device identifier")
    encoded = device_id.encode("utf-8")
    if not 1 <= len(encoded) <= 256:
        raise ValueError("invalid device identifier")
    return hashlib.sha256(encoded).digest()


def create(db, digest):
    token = secrets.token_urlsafe(32)
    user_id = database.create_device_identity(
        db, hashlib.sha256(token.encode("ascii")).digest(), digest,
    )
    return {"user_id": str(user_id), "local_token": token}


def valid_identity(transaction, user_id, digest, token):
    if (not isinstance(user_id, str) or not USER_ID.fullmatch(user_id)
            or int(user_id) > 2147483647
            or not isinstance(token, str) or not TOKEN.fullmatch(token)):
        return False
    stored_hash = transaction.device_hash(user_id, hashlib.sha256(token.encode("ascii")).digest())
    return stored_hash is not None and hmac.compare_digest(stored_hash, digest)


def verify(db, user_id, digest, token):
    with database.device_identity_transaction(db) as transaction:
        return valid_identity(transaction, user_id, digest, token)


def create_session(db, user_id, digest, token):
    with database.device_identity_transaction(db, write=True) as transaction:
        if not valid_identity(transaction, user_id, digest, token):
            return None
        session_id = secrets.token_urlsafe(32)
        transaction.save_session(user_id, hashlib.sha256(session_id.encode("ascii")).digest())
        transaction.commit()
        return session_id


def verify_session(db, user_id, digest, token, session_id, revoke=False):
    if not isinstance(session_id, str) or not TOKEN.fullmatch(session_id):
        return False
    with database.device_identity_transaction(db, write=revoke) as transaction:
        if not valid_identity(transaction, user_id, digest, token):
            return False
        session_hash = hashlib.sha256(session_id.encode("ascii")).digest()
        stored_hash = transaction.session_hash(user_id)
        if stored_hash is None or not hmac.compare_digest(stored_hash, session_hash):
            return False
        if revoke:
            transaction.revoke_session(user_id)
            transaction.commit()
        return True
