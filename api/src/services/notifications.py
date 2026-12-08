from __future__ import annotations
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.user_prefs import UserPref

NOTIFICATION_KINDS = (
    "sms",
    "email",
    "webchat",
    "call",
    "lead_created",
    "appointment",
    "task_assigned",
    "team_mention",
)
DEFAULT_UNREAD_WINDOW = timedelta(days=7)
_KIND_PREDICATE = "\n    (\n      (a.kind IN ('sms','email','webchat') AND a.direction = 'inbound')\n      OR (a.kind = 'call' AND a.direction = 'inbound' AND (\n            (a.meta->>'duration_sec') IS NULL\n            OR (a.meta->>'duration_sec')::int = 0\n            OR a.meta->>'disposition' IN ('no_answer','missed','voicemail')\n          ))\n      OR (a.kind = 'lead_created')\n      OR (a.kind = 'appointment' AND a.meta->>'status' IN ('confirmed','cancelled','rescheduled'))\n      OR (a.kind = 'task_assigned')\n      OR (a.kind = 'team_mention')\n    )\n    AND (a.meta->>'target_user_id' IS NULL OR a.meta->>'target_user_id' = :user_id)\n"
_SELECT_COLUMNS = "\n    a.id, a.kind, a.direction, a.body, a.meta, a.contact_id, a.conversation_id,\n    a.created_at, c.first_name AS contact_first_name, c.last_name AS contact_last_name,\n    c.phone AS contact_phone\n"


def default_since() -> datetime:
    return datetime.now(timezone.utc) - DEFAULT_UNREAD_WINDOW


def _contact_name(row: Mapping[str, Any]) -> str | None:
    first = row.get("contact_first_name")
    last = row.get("contact_last_name")
    name = " ".join((p for p in (first, last) if p))
    return name or row.get("contact_phone") or None


def _href_for(row: Mapping[str, Any]) -> str:
    kind = row["kind"]
    contact_id = row.get("contact_id")
    meta = row.get("meta") or {}
    if kind in ("sms", "email", "webchat", "call"):
        conv_id = row.get("conversation_id") or meta.get("conversation_id")
        if conv_id:
            return f"/dashboard/inbox?conversation={conv_id}"
        if contact_id:
            return f"/dashboard/contacts/{contact_id}"
        return "/dashboard/inbox"
    if kind == "lead_created":
        return f"/dashboard/contacts/{contact_id}" if contact_id else "/dashboard/contacts"
    if kind == "appointment":
        return "/dashboard/calendars"
    if kind == "task_assigned":
        task_id = meta.get("task_id")
        return f"/dashboard/tasks?task={task_id}" if task_id else "/dashboard/tasks"
    if kind == "team_mention":
        channel_id = meta.get("channel_id")
        return f"/dashboard/team?channel={channel_id}" if channel_id else "/dashboard/team"
    return "/dashboard"


def format_notification(row: Mapping[str, Any]) -> dict[str, Any]:
    kind = row["kind"]
    meta = row.get("meta") or {}
    if kind == "appointment":
        status = meta.get("status")
        title = {
            "confirmed": "Appointment booked",
            "rescheduled": "Appointment rescheduled",
            "cancelled": "Appointment canceled",
        }.get(status, "Appointment canceled")
    elif kind == "team_mention":
        channel_name = meta.get("channel_name")
        title = f"You were mentioned in #{channel_name}" if channel_name else "You were mentioned"
    elif kind == "task_assigned":
        ident = meta.get("task_identifier")
        title = f"Task {ident} assigned to you" if ident else "Task assigned to you"
    elif kind == "call":
        name = _contact_name(row)
        if meta.get("disposition") == "voicemail":
            title = f"New voicemail from {name}" if name else "New voicemail"
        else:
            title = f"Missed call from {name}" if name else "Missed call"
    else:
        title = {
            "sms": "New message",
            "email": "New email",
            "webchat": "New web chat message",
            "lead_created": "New lead",
        }.get(kind, kind.replace("_", " ").title())
    body = row.get("body") or ""
    if kind in ("sms", "email", "webchat", "call", "lead_created") and (not body):
        body = _contact_name(row) or ""
    created_at = row["created_at"]
    created_at_iso = created_at.isoformat() if hasattr(created_at, "isoformat") else created_at
    return {
        "id": str(row["id"]),
        "kind": kind,
        "title": title,
        "body": body[:280],
        "href": _href_for(row),
        "created_at": created_at_iso,
        "contact_id": str(row["contact_id"]) if row.get("contact_id") else None,
    }


async def list_notifications(
    db: AsyncSession, *, org_id: uuid.UUID, user_id: uuid.UUID, limit: int = 20, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    params = {"org_id": org_id, "user_id": str(user_id), "limit": limit, "offset": offset}
    rows = (
        (
            await db.execute(
                text(
                    f"\n                SELECT {_SELECT_COLUMNS}, COUNT(*) OVER() AS total_count\n                FROM crm.activities a\n                LEFT JOIN crm.contacts c ON c.id = a.contact_id\n                WHERE a.org_id = :org_id AND {_KIND_PREDICATE}\n                ORDER BY a.created_at DESC\n                LIMIT :limit OFFSET :offset\n                "
                ),
                params,
            )
        )
        .mappings()
        .all()
    )
    if rows:
        total = int(rows[0]["total_count"])
    elif offset > 0:
        total = int(
            (
                await db.execute(
                    text(
                        f"\n                        SELECT COUNT(*) FROM crm.activities a\n                        WHERE a.org_id = :org_id AND {_KIND_PREDICATE}\n                        "
                    ),
                    {"org_id": org_id, "user_id": str(user_id)},
                )
            ).scalar_one()
        )
    else:
        total = 0
    return ([format_notification(r) for r in rows], total)


async def count_unread(
    db: AsyncSession, *, org_id: uuid.UUID, user_id: uuid.UUID, since: datetime
) -> int:
    result = await db.execute(
        text(
            f"\n            SELECT COUNT(*) FROM crm.activities a\n            WHERE a.org_id = :org_id AND a.created_at > :since AND {_KIND_PREDICATE}\n            "
        ),
        {"org_id": org_id, "user_id": str(user_id), "since": since},
    )
    return int(result.scalar_one())


_UNREAD_CACHE_TTL_SECONDS = 10.0
_unread_cache: dict[tuple[str, str], tuple[float, int]] = {}


def _unread_cache_key(org_id: uuid.UUID, user_id: uuid.UUID) -> tuple[str, str]:
    return (str(org_id), str(user_id))


def invalidate_unread_count(*, org_id: uuid.UUID, user_id: uuid.UUID) -> None:
    _unread_cache.pop(_unread_cache_key(org_id, user_id), None)


async def cached_unread_count(db: AsyncSession, *, org_id: uuid.UUID, user_id: uuid.UUID) -> int:
    key = _unread_cache_key(org_id, user_id)
    now = time.monotonic()
    cached = _unread_cache.get(key)
    if cached is not None and cached[0] > now:
        return cached[1]
    cursor = await get_read_cursor(db, user_id=user_id, org_id=org_id)
    since = cursor or default_since()
    count = await count_unread(db, org_id=org_id, user_id=user_id, since=since)
    _unread_cache[key] = (now + _UNREAD_CACHE_TTL_SECONDS, count)
    return count


async def get_read_cursor(
    db: AsyncSession, *, user_id: uuid.UUID, org_id: uuid.UUID
) -> datetime | None:
    row = (
        await db.execute(select(UserPref).where(UserPref.user_id == user_id))
    ).scalar_one_or_none()
    if row is None:
        return None
    raw = ((row.prefs or {}).get("notifications_read_at") or {}).get(str(org_id))
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


async def set_read_cursor(
    db: AsyncSession, *, user_id: uuid.UUID, org_id: uuid.UUID, at: datetime
) -> datetime:
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    row = (
        await db.execute(select(UserPref).where(UserPref.user_id == user_id))
    ).scalar_one_or_none()
    prefs = dict(row.prefs) if row is not None else {}
    read_map = dict(prefs.get("notifications_read_at") or {})
    prior: datetime | None = None
    prior_raw = read_map.get(str(org_id))
    if prior_raw:
        try:
            prior = datetime.fromisoformat(prior_raw)
        except ValueError:
            prior = None
    final = max(at, prior) if prior else at
    read_map[str(org_id)] = final.isoformat()
    prefs["notifications_read_at"] = read_map
    stmt = (
        pg_insert(UserPref)
        .values(user_id=user_id, prefs=prefs)
        .on_conflict_do_update(
            index_elements=[UserPref.user_id], set_={"prefs": prefs, "updated_at": func.now()}
        )
    )
    await db.execute(stmt)
    await db.flush()
    return final
