from __future__ import annotations
import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Tenant
from src.services.agent_context import build_contact_context
from src.services.lead_scoring import RUBRIC_VERSION, score_from_context

log = logging.getLogger(__name__)


def _reason(result: dict[str, Any]) -> str:
    factors = result.get("factors") or []
    top = [f["detail"] for f in factors[:3] if f.get("detail")]
    band = result.get("band", "cold")
    if not top:
        return f"{band.title()} ({result.get('score', 0)}/100) - no strong signals yet."
    return f"{band.title()} ({result.get('score', 0)}/100): " + "; ".join(top) + "."


async def resolve_scoring_config(db: AsyncSession, org_id: uuid.UUID) -> bool:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    cfg = ((tenant.agent_config or {}).get("auto_enrich") if tenant else None) or {}
    return cfg.get("scoring", True) is not False


async def live_score_run(db: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID) -> Any:
    from src.core.models.lead_intel import LeadScoreRun

    return (
        await db.execute(
            select(LeadScoreRun)
            .where(
                LeadScoreRun.org_id == org_id,
                LeadScoreRun.contact_id == contact_id,
                LeadScoreRun.rubric_version == RUBRIC_VERSION,
            )
            .order_by(LeadScoreRun.scored_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def score_and_persist(
    db: AsyncSession,
    org_id: uuid.UUID,
    contact_id: uuid.UUID,
    *,
    allowed_org_ids: set[uuid.UUID] | None = None,
) -> dict[str, Any] | None:
    from src.core.models.lead_intel import LeadScoreRun

    ctx = await build_contact_context(db, contact_id, allowed_org_ids=allowed_org_ids or {org_id})
    if ctx is None:
        return None
    result = score_from_context(ctx)
    reason = _reason(result)
    contact = (
        await db.execute(select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id))
    ).scalar_one_or_none()
    if contact is None:
        return None
    prior = await live_score_run(db, org_id, contact_id)
    now = datetime.now(timezone.utc)
    inputs_hash = hashlib.sha256(json.dumps(ctx, sort_keys=True, default=str).encode()).hexdigest()
    db.add(
        LeadScoreRun(
            org_id=org_id,
            contact_id=contact_id,
            rubric_version=RUBRIC_VERSION,
            score=result["score"],
            band=result["band"],
            factors=result["factors"],
            reason=reason,
            inputs_hash=inputs_hash,
            scored_at=now,
            expires_at=None,
            supersedes_id=prior.id if prior is not None else None,
        )
    )
    await db.flush()
    custom = dict(contact.custom or {})
    custom["lead_score"] = result["score"]
    custom["lead_score_band"] = result["band"]
    custom["lead_score_reason"] = reason
    custom["lead_score_at"] = now.isoformat()
    contact.custom = custom
    if hasattr(contact, "updated_by"):
        contact.updated_by = "agent:scoring"
    await db.flush()
    return result | {"reason": reason}


async def _engaged_contact_ids(
    db: AsyncSession, org_id: uuid.UUID, *, days: int, limit: int
) -> list[uuid.UUID]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT c.id\n                FROM crm.contacts c\n                WHERE c.org_id = :o AND (\n                    EXISTS (\n                        SELECT 1 FROM crm.activities a\n                        WHERE a.org_id = :o AND a.contact_id = c.id AND a.direction = 'inbound'\n                          AND a.created_at > now() - make_interval(days => :days)\n                    )\n                    OR EXISTS (\n                        SELECT 1 FROM crm.opportunities o\n                        WHERE o.org_id = :o AND o.contact_id = c.id AND o.status = 'open'\n                    )\n                )\n                ORDER BY c.id\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "days": days, "lim": limit},
            )
        )
        .scalars()
        .all()
    )
    return [r for r in rows]


async def score_engaged_leads(
    db: AsyncSession, org_id: uuid.UUID, *, days: int = 30, limit: int = 50
) -> dict[str, Any]:
    if not await resolve_scoring_config(db, org_id):
        return {
            "org_id": str(org_id),
            "status": "disabled",
            "engaged": 0,
            "scored": 0,
            "bands": {"hot": 0, "warm": 0, "cold": 0},
        }
    ids = await _engaged_contact_ids(db, org_id, days=days, limit=limit)
    scored = 0
    bands: dict[str, int] = {"hot": 0, "warm": 0, "cold": 0}
    for cid in ids:
        res = await score_and_persist(db, org_id, cid)
        if res:
            scored += 1
            bands[res.get("band", "cold")] = bands.get(res.get("band", "cold"), 0) + 1
    return {"org_id": str(org_id), "engaged": len(ids), "scored": scored, "bands": bands}
