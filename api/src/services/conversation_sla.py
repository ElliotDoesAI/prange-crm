from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any

SETTINGS_KEY = "conversation_sla"
DEFAULT_RESPONSE_MINUTES = 1440
DEFAULT_ENABLED = True
DEFAULT_WARNING_RATIO = 0.75
_MIN_RESPONSE_MINUTES = 1
_MAX_RESPONSE_MINUTES = 60 * 24 * 30
STATE_OK = "ok"
STATE_DUE_SOON = "due_soon"
STATE_OVERDUE = "overdue"


def parse_sla_config(settings: dict[str, Any] | None) -> dict:
    raw = (settings or {}).get(SETTINGS_KEY)
    if not isinstance(raw, dict):
        raw = {}
    minutes = DEFAULT_RESPONSE_MINUTES
    rm = raw.get("response_minutes")
    if isinstance(rm, bool):
        rm = None
    if isinstance(rm, (int, float)):
        try:
            minutes = int(rm)
        except (ValueError, OverflowError):
            minutes = DEFAULT_RESPONSE_MINUTES
    minutes = max(_MIN_RESPONSE_MINUTES, min(_MAX_RESPONSE_MINUTES, minutes))
    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        enabled = DEFAULT_ENABLED
    ratio = DEFAULT_WARNING_RATIO
    wr = raw.get("warning_ratio")
    if isinstance(wr, bool):
        wr = None
    if isinstance(wr, (int, float)):
        wr = float(wr)
        if 0.0 < wr <= 1.0:
            ratio = wr
    return {"response_minutes": minutes, "enabled": enabled, "warning_ratio": ratio}


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def age_minutes(*, last_message_at: datetime | None, now: datetime) -> float | None:
    if last_message_at is None:
        return None
    delta = _ensure_aware(now) - _ensure_aware(last_message_at)
    return delta.total_seconds() / 60.0


def is_overdue(
    *,
    last_message_at: datetime | None,
    last_direction: str | None,
    now: datetime,
    response_minutes: int,
) -> bool:
    if last_direction != "inbound":
        return False
    if response_minutes <= 0:
        return False
    age = age_minutes(last_message_at=last_message_at, now=now)
    if age is None:
        return False
    return age > response_minutes


def sla_state(
    *,
    last_message_at: datetime | None,
    last_direction: str | None,
    now: datetime,
    response_minutes: int,
    warning_ratio: float = DEFAULT_WARNING_RATIO,
) -> str:
    if last_direction != "inbound" or response_minutes <= 0:
        return STATE_OK
    age = age_minutes(last_message_at=last_message_at, now=now)
    if age is None:
        return STATE_OK
    if age > response_minutes:
        return STATE_OVERDUE
    if age >= response_minutes * warning_ratio:
        return STATE_DUE_SOON
    return STATE_OK


def overdue_cutoff(*, now: datetime, response_minutes: int) -> datetime:
    return _ensure_aware(now) - timedelta(minutes=max(0, response_minutes))
