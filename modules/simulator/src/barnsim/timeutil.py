"""Time helpers: ISO formatting, durations like '90m' or '-14h', site-local hours."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

SITE_TZ = ZoneInfo("Africa/Algiers")
_DURATION = re.compile(r"^([+-])?(\d+(?:\.\d+)?)(s|m|h|d)$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def iso(ts: datetime) -> str:
    """UTC ISO 8601 with milliseconds and a trailing Z (common.v1#/$defs/ts)."""
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_duration(text: str | int | float) -> timedelta:
    """'30s', '15m', '-14h', '+2d' -> timedelta. Plain numbers are seconds."""
    if isinstance(text, int | float):
        return timedelta(seconds=text)
    m = _DURATION.match(str(text).strip())
    if not m:
        raise ValueError(f"bad duration {text!r}: use e.g. '30s', '15m', '-14h', '2d'")
    sign, value, unit = m.groups()
    delta = timedelta(**{_UNITS[unit]: float(value)})
    return -delta if sign == "-" else delta


def parse_ts(text: str) -> datetime:
    ts = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError(f"timestamp needs a timezone: {text!r}")
    return ts.astimezone(UTC)


def floor_minute(ts: datetime) -> datetime:
    return ts.replace(second=0, microsecond=0)


def local_hour(ts: datetime) -> float:
    """Hour of day in the site timezone, as a float (6.5 = 06:30)."""
    local = ts.astimezone(SITE_TZ)
    return local.hour + local.minute / 60


def local_day(ts: datetime) -> int:
    """Proleptic ordinal of the site-local date (stable key for per-day randomness)."""
    return ts.astimezone(SITE_TZ).date().toordinal()
