from __future__ import annotations
import re
import uuid
from datetime import datetime
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import Organization, OrgMember
from src.core.models.team import TEAM_NONHUMAN_AUTHORS, TeamChannel, TeamMember, TeamMessage
from src.core.tenancy import AGENCY_ORG_ID

TEAM_CHAT_ORG_ID = AGENCY_ORG_ID
TEAM_ORG_TYPES = ("platform", "agency")
BOT_PRINCIPAL = "bot:assistant"
BOT_NAME = "Assistant"
_MENTION_RE = re.compile("(?<![\\w])@([a-zA-Z0-9_.\\-]+)")


async def resolve_team_org(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    rows = (
        await db.execute(
            select(Organization.id, Organization.org_type)
            .join(OrgMember, OrgMember.org_id == Organization.id)
            .where(
                OrgMember.user_id == user_id,
                OrgMember.is_client.is_(False),
                Organization.org_type.in_(TEAM_ORG_TYPES),
            )
        )
    ).all()
    if not rows:
        return None
    for org_id, org_type in rows:
        if org_type == "platform":
            return org_id
    return rows[0][0]


def principal_user_id(principal: str) -> uuid.UUID | None:
    if not principal or not principal.startswith("user:"):
        return None
    try:
        return uuid.UUID(principal.split(":", 1)[1])
    except (ValueError, IndexError):
        return None


async def resolve_user_identities(
    db: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, str | None]]:
    if not user_ids:
        return {}
    try:
        rows = await db.execute(
            text(
                "select id, email, coalesce(raw_user_meta_data->>'full_name', raw_user_meta_data->>'name') as full_name from auth.users where id = ANY(:ids)"
            ),
            {"ids": user_ids},
        )
    except Exception:
        return {}
    out: dict[uuid.UUID, dict[str, str | None]] = {}
    for row in rows:
        name = row.full_name
        if not name and row.email:
            name = row.email.split("@")[0].replace(".", " ").title()
        out[row.id] = {"email": row.email, "name": name}
    return out


async def get_channel_by_id(
    db: AsyncSession, org_id: uuid.UUID, channel_id: uuid.UUID
) -> TeamChannel | None:
    return (
        await db.execute(
            select(TeamChannel).where(TeamChannel.id == channel_id, TeamChannel.org_id == org_id)
        )
    ).scalar_one_or_none()


async def ensure_channel(
    db: AsyncSession,
    org_id: uuid.UUID,
    name: str,
    *,
    display_name: str | None = None,
    description: str | None = None,
    purpose: str | None = None,
    kind: str = "channel",
    created_by: str = "system",
) -> TeamChannel:
    name = (name or "").strip()
    existing = (
        await db.execute(
            select(TeamChannel).where(TeamChannel.org_id == org_id, TeamChannel.name == name)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    ch = TeamChannel(
        org_id=org_id,
        name=name,
        display_name=display_name or name.replace("-", " ").title(),
        description=description,
        purpose=purpose,
        kind=kind,
        created_by=created_by,
    )
    db.add(ch)
    await db.flush()
    await db.refresh(ch)
    return ch


def dm_channel_name(principal_a: str, principal_b: str) -> str:
    a, b = sorted([principal_a.strip(), principal_b.strip()])
    return f"dm:{a}|{b}"


async def ensure_dm_channel(
    db: AsyncSession, org_id: uuid.UUID, principal_a: str, principal_b: str
) -> TeamChannel:
    name = dm_channel_name(principal_a, principal_b)
    ch = (
        await db.execute(
            select(TeamChannel).where(TeamChannel.org_id == org_id, TeamChannel.name == name)
        )
    ).scalar_one_or_none()
    if ch is None:
        ch = TeamChannel(
            org_id=org_id,
            name=name,
            display_name="Direct message",
            kind="dm",
            is_private=True,
            created_by=principal_a,
            meta={"participants": sorted([principal_a, principal_b])},
        )
        db.add(ch)
        await db.flush()
        await db.refresh(ch)
    for p in (principal_a, principal_b):
        existing = (
            await db.execute(
                select(TeamMember).where(TeamMember.channel_id == ch.id, TeamMember.principal == p)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(TeamMember(org_id=org_id, channel_id=ch.id, principal=p))
    await db.flush()
    return ch


def parse_mentions(body: str | None) -> list[str]:
    if not body:
        return []
    out: list[str] = []
    for tok in _MENTION_RE.findall(body):
        low = tok.lower()
        if low in ("assistant", "bot"):
            principal = BOT_PRINCIPAL
        else:
            principal = f"name:{low}"
        if principal not in out:
            out.append(principal)
    return out


def _norm(s: str | None) -> str:
    return "".join((ch for ch in (s or "").lower() if ch.isalnum()))


def _candidate_tokens(ident: dict[str, str | None]) -> set[str]:
    import re

    cands: set[str] = set()
    full = ident.get("name") or ""
    if full:
        cands.add(_norm(full))
        for w in full.split():
            if _norm(w):
                cands.add(_norm(w))
    local = (ident.get("email") or "").split("@")[0]
    if local:
        cands.add(_norm(local))
        for seg in re.split("[^a-zA-Z]+", local):
            if seg:
                cands.add(seg.lower())
    return {c for c in cands if c}


async def resolve_mentions(
    db: AsyncSession, org_id: uuid.UUID, raw_mentions: list[str] | None
) -> list[str]:
    raw = raw_mentions or []
    name_tokens = [m.split(":", 1)[1] for m in raw if m.startswith("name:")]
    if not name_tokens:
        return raw
    member_ids = (
        (await db.execute(select(OrgMember.user_id).where(OrgMember.org_id == org_id)))
        .scalars()
        .all()
    )
    idents = await resolve_user_identities(db, list(member_ids))
    if not idents:
        return raw
    user_cands: dict[uuid.UUID, set[str]] = {
        uid: _candidate_tokens(ident) for uid, ident in idents.items()
    }

    def _resolve_one(token: str) -> uuid.UUID | None:
        t = _norm(token)
        if not t:
            return None
        exact = [uid for uid, cands in user_cands.items() if t in cands]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            return None
        prefix = [uid for uid, cands in user_cands.items() if any((c.startswith(t) for c in cands))]
        return prefix[0] if len(prefix) == 1 else None

    out: list[str] = []
    for m in raw:
        if m.startswith("name:"):
            uid = _resolve_one(m.split(":", 1)[1])
            out.append(f"user:{uid}" if uid is not None else m)
        elif m not in out:
            out.append(m)
    return out


async def post_message(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    channel: TeamChannel | uuid.UUID | str,
    author: str,
    author_name: str | None = None,
    body: str | None = None,
    attachments: list[dict] | None = None,
    mentions: list[str] | None = None,
    thread_root_id: uuid.UUID | None = None,
    meta: dict | None = None,
) -> TeamMessage:
    if isinstance(channel, TeamChannel):
        ch = channel
    elif isinstance(channel, uuid.UUID):
        ch = await get_channel_by_id(db, org_id, channel)
        if ch is None:
            raise ValueError(f"channel {channel} not found in org {org_id}")
    else:
        ch = await ensure_channel(db, org_id, str(channel))
    if mentions is None:
        mentions = parse_mentions(body)
    msg = TeamMessage(
        org_id=org_id,
        channel_id=ch.id,
        thread_root_id=thread_root_id,
        author=author,
        author_name=author_name,
        body=body,
        attachments=attachments or [],
        mentions=mentions or [],
        meta=meta or {},
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def is_bot_author(author: str) -> bool:
    return author in TEAM_NONHUMAN_AUTHORS or author.startswith("bot:")


def serialize_channel(ch: TeamChannel, *, unread: int | None = None) -> dict[str, Any]:
    out = {
        "id": str(ch.id),
        "name": ch.name,
        "display_name": ch.display_name or ch.name,
        "description": ch.description,
        "kind": ch.kind,
        "is_private": ch.is_private,
        "is_archived": ch.is_archived,
        "purpose": ch.purpose,
        "category": getattr(ch, "category", None),
        "sort_order": getattr(ch, "sort_order", 100)
        if getattr(ch, "sort_order", None) is not None
        else 100,
        "created_at": _iso(ch.created_at),
    }
    if unread is not None:
        out["unread"] = unread
    return out


def serialize_message(m: TeamMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "seq": m.seq,
        "channel_id": str(m.channel_id),
        "thread_root_id": str(m.thread_root_id) if m.thread_root_id else None,
        "author": m.author,
        "author_name": m.author_name,
        "is_bot": is_bot_author(m.author),
        "body": m.body if m.deleted_at is None else None,
        "attachments": m.attachments if m.deleted_at is None else [],
        "mentions": m.mentions,
        "meta": m.meta,
        "edited_at": _iso(m.edited_at),
        "deleted_at": _iso(m.deleted_at),
        "created_at": _iso(m.created_at),
    }
