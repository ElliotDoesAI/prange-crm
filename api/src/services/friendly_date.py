from __future__ import annotations
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "UTC"
_TZ_LABELS = {
    "CST": "CT",
    "CDT": "CT",
    "EST": "ET",
    "EDT": "ET",
    "MST": "MT",
    "MDT": "MT",
    "PST": "PT",
    "PDT": "PT",
    "AKST": "AKT",
    "AKDT": "AKT",
    "HST": "HT",
}


def _parse_iso(value: str) -> datetime | None:
    s = (value or "").strip()
    if not s or ("T" not in s and " " not in s):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def is_iso_datetime(value: object) -> bool:
    if isinstance(value, datetime):
        return True
    if isinstance(value, str):
        return _parse_iso(value) is not None
    return False


def _tz_label(dt_local: datetime) -> str:
    abbrev = dt_local.strftime("%Z") or ""
    if not abbrev:
        return ""
    return _TZ_LABELS.get(abbrev, abbrev)


def format_friendly(value: object, tz: str | None = None) -> str:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        parsed = _parse_iso(value)
        if parsed is None:
            return value
        dt = parsed
    else:
        return str(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(tz or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo(DEFAULT_TZ)
    local = dt.astimezone(zone)
    weekday = local.strftime("%A")
    hour12 = local.hour % 12 or 12
    minute = local.minute
    meridiem = "am" if local.hour < 12 else "pm"
    clock = f"{hour12}{meridiem}" if minute == 0 else f"{hour12}:{minute:02d}{meridiem}"
    label = _tz_label(local)
    return f"{weekday} {clock} {label}".strip()
