"""服务端统一的 UTC 日历时间与 Unix 秒数。"""

import time
from datetime import datetime, timezone


def unix_seconds():
    return int(time.time())


def utc_now():
    return datetime.now(timezone.utc)


def format_utc(value, format_string):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("time must have a timezone")
    return value.astimezone(timezone.utc).strftime(format_string)


def utc_iso_timestamp():
    return utc_now().isoformat(timespec="seconds")
