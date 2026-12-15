"""自建本地士气、斗志计时规则；不代表原版服务器。"""

from dataclasses import dataclass

import database
import server_clock


MAX_INT = 2 ** 31 - 1


@dataclass(frozen=True)
class Rules:
    stamina_max: int
    stamina_interval: int
    bp_max: int
    bp_interval: int

    def __post_init__(self):
        if any(type(value) is not int or not 1 <= value <= MAX_INT for value in (
                self.stamina_max, self.stamina_interval, self.bp_max, self.bp_interval)):
            raise ValueError("invalid recovery rules")
        if (self.stamina_max * self.stamina_interval > MAX_INT
                or self.bp_max * self.bp_interval > MAX_INT):
            raise ValueError("recovery duration exceeds client range")
        for interval in (self.stamina_interval, self.bp_interval):
            if interval > 3600 or 3600 // (3600 // interval) != interval:
                raise ValueError("recovery interval cannot be represented by client rate")


class RecoveryConflict(Exception):
    pass


def load_rules(environ):
    names = ("PAZUANI_TEST_STAMINA_MAX", "PAZUANI_TEST_STAMINA_INTERVAL",
             "PAZUANI_TEST_BP_MAX", "PAZUANI_TEST_BP_INTERVAL")
    values = [environ.get(name) for name in names]
    if not any(value is not None for value in values):
        return None
    if any(value is None or not value.isascii() or not value.isdecimal() for value in values):
        raise ValueError("all local recovery rules are required")
    return Rules(*(int(value) for value in values))


def initialize(db):
    database.initialize_recovery(db)


def _advance(value, anchor, maximum, interval, now):
    if not 0 <= value <= maximum or now < anchor:
        raise RecoveryConflict("invalid recovery state or clock")
    if value == maximum:
        return value, anchor
    gained = (now - anchor) // interval
    if gained >= maximum - value:
        return maximum, now
    return value + gained, anchor + gained * interval


def update(db, user_id, rules, *, resource=None, amount=0, now=None):
    """教程完成后读取或消耗本地资源；不作为客户端直接授权的扣款接口。"""
    if (not isinstance(rules, Rules) or resource not in (None, "stamina", "bp")
            or type(amount) is not int or amount < 0
            or (resource is None and amount != 0)
            or (resource is not None and not 1 <= amount <= MAX_INT)):
        raise ValueError("invalid recovery request")
    policy = (rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval)
    with database.recovery_transaction(db) as transaction:
        now = server_clock.unix_seconds() if now is None else now
        if type(now) is not int or not 0 <= now <= MAX_INT:
            raise ValueError("invalid recovery time")
        row = transaction.initial_bp(user_id)
        if row is None:
            return None
        existing = transaction.read(user_id)
        if existing is None:
            if row[0] > rules.bp_max:
                raise RecoveryConflict("existing BP exceeds local maximum")
            stamina, stamina_anchor, bp, bp_anchor = rules.stamina_max, now, row[0], now
        else:
            if existing[4:] != policy:
                raise RecoveryConflict("recovery rules changed for existing save")
            stamina, stamina_anchor = _advance(
                existing[0], existing[1], rules.stamina_max, rules.stamina_interval, now)
            bp, bp_anchor = _advance(
                existing[2], existing[3], rules.bp_max, rules.bp_interval, now)
        if resource == "stamina":
            if amount > stamina:
                raise LookupError("insufficient stamina")
            if stamina == rules.stamina_max:
                stamina_anchor = now
            stamina -= amount
        elif resource == "bp":
            if amount > bp:
                raise LookupError("insufficient BP")
            if bp == rules.bp_max:
                bp_anchor = now
            bp -= amount
        transaction.save(user_id, stamina, stamina_anchor, bp, bp_anchor, policy)
        return {
            "stamina": stamina, "stamina_max": rules.stamina_max,
            "stamina_next": 0 if stamina == rules.stamina_max else stamina_anchor + rules.stamina_interval - now,
            "stamina_full": 0 if stamina == rules.stamina_max else (
                stamina_anchor + (rules.stamina_max - stamina) * rules.stamina_interval - now),
            "bp": bp, "bp_max": rules.bp_max,
            "bp_next": 0 if bp == rules.bp_max else bp_anchor + rules.bp_interval - now,
            "bp_full": 0 if bp == rules.bp_max else (
                bp_anchor + (rules.bp_max - bp) * rules.bp_interval - now),
        }
