from __future__ import annotations

import time
import datetime

def current_time_ns() -> int:
    """Return current time in nanoseconds since epoch."""
    return time.time_ns()

def current_time_ms() -> int:
    """Return current time in milliseconds since epoch."""
    return int(time.time() * 1000)

def ns_to_datetime(ns: int) -> datetime.datetime:
    """Convert nanoseconds timestamp to datetime."""
    return datetime.datetime.fromtimestamp(ns / 1e9, tz=datetime.timezone.utc)

def format_ns_timestamp(ns: int) -> str:
    """Format nanoseconds timestamp to ISO8601 string."""
    dt = ns_to_datetime(ns)
    return dt.isoformat(timespec='microseconds')

def is_active_trading_session() -> bool:
    """
    Check if the current time is within active trading session.
    Crypto is 24/7, but we might want to schedule maintenance windows.
    Returns True by default for crypto.
    """
    return True
