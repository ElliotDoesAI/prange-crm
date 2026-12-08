from __future__ import annotations
import logging
import uuid
from typing import Any, Awaitable, Callable
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.seams import DeviceToken

logger = logging.getLogger(__name__)
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
PUSH_EVENTS: dict[str, str] = {
    "message_received": "New message",
    "inbound_message": "New message",
    "lead_created": "New lead",
    "appointment_booked": "Appointment booked",
    "appointment_rescheduled": "Appointment rescheduled",
    "appointment_canceled": "Appointment canceled",
    "appointment_cancelled": "Appointment canceled",
    "hot_lead": "Hot lead",
    "hot_lead_alert": "Hot lead",
    "conversation_assigned": "Conversation assigned to you",
    "team_message": "New team message",
    "team_mention": "You were mentioned",
    "team_dm": "New direct message",
}
Transport = Callable[[list[dict[str, Any]]], Awaitable[None]]


async def _default_transport(messages: list[dict[str, Any]]) -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            EXPO_PUSH_URL,
            json=messages,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        resp.raise_for_status()


def build_messages(
    tokens: list[str], title: str, body: str, data: dict[str, Any]
) -> list[dict[str, Any]]:
    return [
        {"to": t, "title": title, "body": body, "sound": "default", "data": data} for t in tokens
    ]


def _body_for(event: str, data: dict[str, Any]) -> str:
    name = (data or {}).get("contact_name") or (data or {}).get("name") or ""
    if event in ("message_received", "inbound_message"):
        preview = str((data or {}).get("body") or (data or {}).get("text") or "")[:80]
        return f"{name}: {preview}".strip(": ") or "You have a new message"
    if event == "lead_created":
        return f"New lead{(f': {name}' if name else '')}"
    if event.startswith("appointment"):
        return f"{PUSH_EVENTS.get(event, 'Appointment update')}{(f' - {name}' if name else '')}"
    if event in ("hot_lead", "hot_lead_alert"):
        return f"Hot lead{(f': {name}' if name else '')} - follow up now"
    if event == "conversation_assigned":
        return f"A conversation{(f' with {name}' if name else '')} was assigned to you"
    if event in ("team_message", "team_mention", "team_dm"):
        author = (data or {}).get("author_name") or "Someone"
        preview = str((data or {}).get("body") or "")[:90]
        return f"{author}: {preview}".strip(": ") or PUSH_EVENTS.get(event, "New message")
    return PUSH_EVENTS.get(event, "Update")


_PUSH_TIME_KEYS = ("when", "at", "time", "start", "booked_at", "created_at", "occurred_at", "ts")


def localize_push(body: str, data: dict[str, Any], tz: str) -> tuple[str, dict[str, Any]]:
    from src.services.friendly_date import format_friendly, is_iso_datetime

    out: dict[str, Any] = {**(data or {}), "tz": tz}
    instant = None
    for k in _PUSH_TIME_KEYS:
        v = out.get(k)
        if v and is_iso_datetime(v):
            instant = v
            break
    if instant is None:
        return (body, out)
    try:
        local = format_friendly(instant, tz)
    except Exception:
        return (body, out)
    if local:
        out["local_time"] = local
        if local not in (body or ""):
            body = f"{body} · {local}".strip(" ·") if body else local
    return (body, out)


async def _resolve_org_tz(db: AsyncSession, org_id: uuid.UUID) -> str:
    from src.core.models.organization import Organization
    from src.services.timezone import DEFAULT_TZ, timezone_from_settings

    try:
        row = (
            await db.execute(select(Organization.settings).where(Organization.id == org_id))
        ).first()
        return timezone_from_settings(row[0] if row else None)
    except Exception as exc:
        logger.warning("push.tz_lookup_failed org=%s %s", org_id, str(exc)[:120])
        return DEFAULT_TZ


async def notify_org(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    event: str,
    data: dict[str, Any] | None = None,
    transport: Transport | None = None,
    user_ids: list[uuid.UUID] | None = None,
) -> int:
    if event not in PUSH_EVENTS:
        return 0
    if user_ids is not None and (not user_ids):
        return 0
    data = data or {}
    try:
        stmt = select(DeviceToken.expo_push_token).where(DeviceToken.org_id == org_id)
        if user_ids:
            stmt = stmt.where(DeviceToken.user_id.in_(user_ids))
        tokens = (await db.execute(stmt)).scalars().all()
    except Exception as exc:
        logger.warning("push.token_lookup_failed org=%s %s", org_id, str(exc)[:200])
        return 0
    tokens = [t for t in tokens if t]
    if not tokens:
        return 0
    title = PUSH_EVENTS.get(event, "Update")
    org_tz = await _resolve_org_tz(db, org_id)
    body, data = localize_push(_body_for(event, data), data, org_tz)
    messages = build_messages(tokens, title, body, {"event": event, **data})
    send = transport or _default_transport
    try:
        await send(messages)
    except Exception as exc:
        logger.warning("push.send_failed org=%s event=%s %s", org_id, event, str(exc)[:200])
        return 0
    return len(messages)
