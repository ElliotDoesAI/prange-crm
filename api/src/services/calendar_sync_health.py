from __future__ import annotations
import logging
import uuid
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
SETTINGS_KEY = "calendar_sync_health"
OPERATIONS = ("busy", "create", "reschedule", "cancel")
CODES = ("busy_unverified", "token_unavailable", "provider_error", "calendar_unavailable")
OPERATOR_COPY: dict[str, str] = {
    "busy_unverified": "Google busy times could not be verified - slots may show time that is actually busy.",
    "token_unavailable": "No usable Google connection for this member - reconnect the calendar.",
    "provider_error": "Google calendar sync failed - the CRM booking was still saved.",
    "calendar_unavailable": "The target Google calendar could not be written - check the selection.",
}
OPERATION_COPY: dict[str, str] = {
    "busy": "Busy-time check",
    "create": "Booking sync to Google",
    "reschedule": "Reschedule sync to Google",
    "cancel": "Cancel sync to Google",
}


def _member_key(member_user_id) -> str:
    if not member_user_id:
        return "org"
    return str(member_user_id)


def sanitize_code(raw: str | None) -> str:
    if raw in CODES:
        return raw
    return "provider_error"


def warnings_map(org_settings: dict | None) -> dict:
    health = (org_settings or {}).get(SETTINGS_KEY)
    return dict(health) if isinstance(health, dict) else {}


def member_warnings(org_settings: dict | None, member_user_id) -> dict:
    entry = warnings_map(org_settings).get(_member_key(member_user_id))
    if not isinstance(entry, dict):
        return {}
    return {op: dict(w) for op, w in entry.items() if op in OPERATIONS and isinstance(w, dict)}


def has_warnings(org_settings: dict | None, member_user_id=None) -> bool:
    if member_user_id is not None:
        return bool(member_warnings(org_settings, member_user_id))
    return any(
        (
            isinstance(entry, dict) and any((op in OPERATIONS for op in entry))
            for entry in warnings_map(org_settings).values()
        )
    )


def operator_message(operation: str, code: str | None) -> str:
    code = sanitize_code(code)
    action = OPERATION_COPY.get(operation, "Calendar sync")
    return f"{action}: {OPERATOR_COPY[code]}"


def with_failure(org_settings: dict | None, member_user_id, operation: str, code: str) -> dict:
    if operation not in OPERATIONS:
        return dict(org_settings or {})
    settings_obj = dict(org_settings or {})
    health = {
        k: dict(v) if isinstance(v, dict) else {} for k, v in warnings_map(settings_obj).items()
    }
    key = _member_key(member_user_id)
    entry = dict(health.get(key) or {})
    entry[operation] = {"code": sanitize_code(code), "at": datetime.now(timezone.utc).isoformat()}
    health[key] = entry
    settings_obj[SETTINGS_KEY] = health
    return settings_obj


def without_failure(
    org_settings: dict | None, member_user_id, operation: str | None = None
) -> dict:
    settings_obj = dict(org_settings or {})
    health = {
        k: dict(v) if isinstance(v, dict) else {} for k, v in warnings_map(settings_obj).items()
    }
    key = _member_key(member_user_id)
    entry = health.get(key)
    if not isinstance(entry, dict):
        return settings_obj
    if operation is None:
        health.pop(key, None)
    else:
        entry.pop(operation, None)
        if entry:
            health[key] = entry
        else:
            health.pop(key, None)
    settings_obj[SETTINGS_KEY] = health
    return settings_obj


async def _savepoint_write(db: AsyncSession, stmt, params: dict, *, org_id) -> None:
    try:
        async with db.begin_nested():
            await db.execute(stmt, params)
    except Exception as exc:
        logger.warning("calendar_sync_health.write_failed org=%s %s", org_id, str(exc)[:160])


_RECORD_STMT = text(
    "UPDATE crm.organizations SET settings = jsonb_set(jsonb_set(COALESCE(settings,'{}'::jsonb), ARRAY['calendar_sync_health'], COALESCE(settings->'calendar_sync_health','{}'::jsonb), true), ARRAY['calendar_sync_health', CAST(:mkey AS text)], (COALESCE(settings->'calendar_sync_health'->CAST(:mkey AS text),'{}'::jsonb) || jsonb_build_object(CAST(:op AS text), jsonb_build_object('code', CAST(:code AS text), 'at', CAST(:at AS text)))), true) WHERE id = :org_id"
)
_CLEAR_OP_STMT = text(
    "UPDATE crm.organizations SET settings = (settings #- ARRAY['calendar_sync_health', CAST(:mkey AS text), CAST(:op AS text)]) WHERE id = :org_id AND (settings #> ARRAY['calendar_sync_health', CAST(:mkey AS text), CAST(:op AS text)]) IS NOT NULL"
)
_PRUNE_MEMBER_STMT = text(
    "UPDATE crm.organizations SET settings = (settings #- ARRAY['calendar_sync_health', CAST(:mkey AS text)]) WHERE id = :org_id AND (settings #> ARRAY['calendar_sync_health', CAST(:mkey AS text)]) = '{}'::jsonb"
)
_CLEAR_MEMBER_STMT = text(
    "UPDATE crm.organizations SET settings = (settings #- ARRAY['calendar_sync_health', CAST(:mkey AS text)]) WHERE id = :org_id AND (settings #> ARRAY['calendar_sync_health', CAST(:mkey AS text)]) IS NOT NULL"
)


async def record_failure(
    db: AsyncSession, *, org_id: uuid.UUID, member_user_id, operation: str, code: str
) -> None:
    if operation not in OPERATIONS:
        return
    await _savepoint_write(
        db,
        _RECORD_STMT,
        {
            "org_id": org_id,
            "mkey": _member_key(member_user_id),
            "op": operation,
            "code": sanitize_code(code),
            "at": datetime.now(timezone.utc).isoformat(),
        },
        org_id=org_id,
    )


async def clear_failure(
    db: AsyncSession, *, org_id: uuid.UUID, member_user_id, operation: str
) -> None:
    if operation not in OPERATIONS:
        return
    try:
        async with db.begin_nested():
            await db.execute(
                _CLEAR_OP_STMT,
                {"org_id": org_id, "mkey": _member_key(member_user_id), "op": operation},
            )
            await db.execute(
                _PRUNE_MEMBER_STMT, {"org_id": org_id, "mkey": _member_key(member_user_id)}
            )
    except Exception as exc:
        logger.warning("calendar_sync_health.clear_failed org=%s %s", org_id, str(exc)[:160])


async def clear_member(db: AsyncSession, *, org_id: uuid.UUID, member_user_id) -> None:
    await _savepoint_write(
        db,
        _CLEAR_MEMBER_STMT,
        {"org_id": org_id, "mkey": _member_key(member_user_id)},
        org_id=org_id,
    )
