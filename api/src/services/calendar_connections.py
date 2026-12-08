from __future__ import annotations
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import Organization

SETTINGS_KEY = "calendar_connections"


def connections_map(org_settings: dict | None) -> dict:
    conns = (org_settings or {}).get(SETTINGS_KEY)
    return conns if isinstance(conns, dict) else {}


def member_entry(org_settings: dict | None, member_user_id) -> dict | None:
    if not member_user_id:
        return None
    entry = connections_map(org_settings).get(str(member_user_id))
    return entry if isinstance(entry, dict) else None


def member_connected_email(org_settings: dict | None, member_user_id) -> str | None:
    entry = member_entry(org_settings, member_user_id)
    email = (entry or {}).get("email")
    return email or None


def member_is_connected(org_settings: dict | None, member_user_id) -> bool:
    return member_connected_email(org_settings, member_user_id) is not None


def member_conflict_calendar_ids(org_settings: dict | None, member_user_id) -> list[str] | None:
    entry = member_entry(org_settings, member_user_id)
    ids = (entry or {}).get("conflict_calendar_ids")
    if isinstance(ids, list):
        clean = [str(c) for c in ids if isinstance(c, str) and c.strip()]
        return clean or None
    return None


def member_write_calendar_id(org_settings: dict | None, member_user_id) -> str | None:
    entry = member_entry(org_settings, member_user_id)
    cid = (entry or {}).get("write_calendar_id")
    return cid if isinstance(cid, str) and cid.strip() else None


async def load_org_settings(db: AsyncSession, org_id: uuid.UUID) -> dict:
    org = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    return dict(org.settings or {}) if org is not None else {}


async def upsert_member_connection(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    member_user_id,
    email: str,
    scopes: str | None,
    connected_at: str | None = None,
) -> None:
    org = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    if org is None:
        return
    settings_obj = dict(org.settings or {})
    conns = dict(settings_obj.get(SETTINGS_KEY) or {})
    prev = (
        conns.get(str(member_user_id)) if isinstance(conns.get(str(member_user_id)), dict) else {}
    )
    entry = {**(prev or {}), "email": email, "scopes": scopes or ""}
    if connected_at:
        entry["connected_at"] = connected_at
    entry.setdefault("write_calendar_id", "primary")
    conns[str(member_user_id)] = entry
    settings_obj[SETTINGS_KEY] = conns
    org.settings = settings_obj
    await db.flush()


async def set_member_calendar_selection(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    member_user_id,
    conflict_calendar_ids: list[str] | None,
    write_calendar_id: str | None,
) -> dict | None:
    org = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    if org is None:
        return None
    settings_obj = dict(org.settings or {})
    conns = dict(settings_obj.get(SETTINGS_KEY) or {})
    entry = conns.get(str(member_user_id))
    if not isinstance(entry, dict):
        return None
    entry = dict(entry)
    if conflict_calendar_ids is None:
        entry.pop("conflict_calendar_ids", None)
    else:
        entry["conflict_calendar_ids"] = [
            str(c) for c in conflict_calendar_ids if isinstance(c, str) and c.strip()
        ]
    entry["write_calendar_id"] = (write_calendar_id or "primary").strip() or "primary"
    conns[str(member_user_id)] = entry
    settings_obj[SETTINGS_KEY] = conns
    org.settings = settings_obj
    await db.flush()
    return entry


async def remove_member_connection(db: AsyncSession, *, org_id: uuid.UUID, member_user_id) -> bool:
    org = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    if org is None:
        return False
    settings_obj = dict(org.settings or {})
    conns = dict(settings_obj.get(SETTINGS_KEY) or {})
    existed = str(member_user_id) in conns
    if existed:
        conns.pop(str(member_user_id), None)
        settings_obj[SETTINGS_KEY] = conns
        org.settings = settings_obj
        await db.flush()
    return existed
