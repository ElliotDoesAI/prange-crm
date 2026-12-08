from __future__ import annotations
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.models.crm import Tenant
from src.core.models.marketing import TriggerLink, TriggerLinkClick
from src.services.automations import emit_event

CODE_PREFIX = "tl_"


def mint_code() -> str:
    return CODE_PREFIX + secrets.token_urlsafe(9)


def _slugify(name: str) -> str:
    s = re.sub("[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:80] or "link"


async def mint_slug(db: AsyncSession, org_id: uuid.UUID, name: str) -> str:
    base = _slugify(name)
    slug = base
    n = 2
    while True:
        exists = await db.scalar(
            select(TriggerLink.id).where(TriggerLink.org_id == org_id, TriggerLink.slug == slug)
        )
        if exists is None:
            return slug
        slug = f"{base}-{n}"
        n += 1


def links_base_url() -> str:
    return (app_settings.trigger_links_base_url or app_settings.public_base_url or "").rstrip("/")


def wrapped_url(link: TriggerLink) -> str:
    base = links_base_url()
    return f"{base}/l/{link.code}"


def link_to_dict(link: TriggerLink, *, total_clicks: int = 0) -> dict:
    return {
        "id": str(link.id),
        "org_id": str(link.org_id),
        "name": link.name,
        "slug": link.slug,
        "code": link.code,
        "destination_url": link.destination_url,
        "wrapped_url": wrapped_url(link),
        "qr_url": f"{links_base_url()}/l/{link.code}/qr.svg",
        "total_clicks": total_clicks,
        "created_at": link.created_at.isoformat() if link.created_at else None,
        "updated_at": link.updated_at.isoformat() if link.updated_at else None,
    }


async def load_link(
    db: AsyncSession, link_id: uuid.UUID, org_id: uuid.UUID | None = None
) -> TriggerLink | None:
    stmt = select(TriggerLink).where(TriggerLink.id == link_id)
    if org_id is not None:
        stmt = stmt.where(TriggerLink.org_id == org_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def load_by_code(db: AsyncSession, code: str) -> TriggerLink | None:
    return (
        await db.execute(select(TriggerLink).where(TriggerLink.code == code))
    ).scalar_one_or_none()


async def list_links_with_counts(
    db: AsyncSession, org_id: uuid.UUID, *, q: str | None = None
) -> list[dict]:
    counts_stmt = (
        select(
            TriggerLinkClick.trigger_link_id,
            func.count(TriggerLinkClick.id).label("total"),
        )
        .where(TriggerLinkClick.org_id == org_id)
        .group_by(TriggerLinkClick.trigger_link_id)
    )
    counts = {
        row.trigger_link_id: int(row.total)
        for row in (await db.execute(counts_stmt)).all()
    }
    links_stmt = select(TriggerLink).where(TriggerLink.org_id == org_id)
    if q:
        links_stmt = links_stmt.where(TriggerLink.name.ilike(f"%{q.strip()}%"))
    links_stmt = links_stmt.order_by(TriggerLink.created_at.desc()).limit(500)
    links = (await db.execute(links_stmt)).scalars().all()
    out: list[dict] = []
    for link in links:
        total = counts.get(link.id, 0)
        out.append(link_to_dict(link, total_clicks=total))
    return out


def usage_scan(tenant: Tenant | None, link: TriggerLink) -> list[str]:
    if tenant is None:
        return []
    rules = ((tenant.agent_config or {}).get("automations") or {}).get("rules") or []
    token = "{{trigger_link." + link.slug + "}}"
    link_id = str(link.id)
    used: list[str] = []
    for rule in rules:
        try:
            blob = json.dumps(rule)
        except (TypeError, ValueError):
            continue
        if token in blob or link_id in blob:
            used.append(str(rule.get("key") or "(unnamed rule)"))
    return used


async def record_click(
    db: AsyncSession,
    link: TriggerLink,
) -> TriggerLinkClick:
    click = TriggerLinkClick(
        org_id=link.org_id,
        trigger_link_id=link.id,
    )
    db.add(click)
    await db.flush()
    await db.refresh(click)
    data: dict = {
        "trigger_link_id": str(link.id),
        "link_slug": link.slug,
        "link_name": link.name,
        "destination_url": link.destination_url,
        "click_id": str(click.id),
    }
    await emit_event(db, org_id=link.org_id, event="trigger_link_clicked", data=data)
    return click


async def link_analytics(db: AsyncSession, link: TriggerLink, *, days: int = 30) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    total_clicks = int(
        await db.scalar(
            select(func.count(TriggerLinkClick.id)).where(
                TriggerLinkClick.trigger_link_id == link.id
            )
        )
        or 0
    )
    series_rows = (
        await db.execute(
            select(
                func.date(TriggerLinkClick.created_at).label("day"),
                func.count(TriggerLinkClick.id).label("cnt"),
            )
            .where(
                TriggerLinkClick.trigger_link_id == link.id, TriggerLinkClick.created_at >= since
            )
            .group_by(func.date(TriggerLinkClick.created_at))
            .order_by(func.date(TriggerLinkClick.created_at))
        )
    ).all()
    series = [{"day": str(row.day), "clicks": int(row.cnt)} for row in series_rows]
    return {"total_clicks": total_clicks, "series": series}


async def resolve_trigger_link_tokens(
    db: AsyncSession, org_id: uuid.UUID
) -> dict[str, str]:
    links = (
        (await db.execute(select(TriggerLink).where(TriggerLink.org_id == org_id))).scalars().all()
    )
    return {f"trigger_link.{link.slug}": wrapped_url(link) for link in links}
