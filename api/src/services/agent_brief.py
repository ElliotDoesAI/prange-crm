from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.agent_budget import create_capped_proposal
from src.services.agent_chat_notifier import post_agent_notice

log = logging.getLogger(__name__)
AGENT = "agent:brief"


async def _default_assignee(db: AsyncSession, org_id: uuid.UUID) -> uuid.UUID | None:
    row = (
        await db.execute(
            text(
                "SELECT user_id FROM crm.org_members WHERE org_id=:o ORDER BY (role IN ('owner','admin')) DESC, created_at NULLS LAST LIMIT 1"
            ),
            {"o": str(org_id)},
        )
    ).scalar()
    return uuid.UUID(str(row)) if row else None


async def _hot_unclaimed(
    db: AsyncSession, org_id: uuid.UUID, *, limit: int
) -> list[dict[str, Any]]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT c.id, coalesce(nullif(trim(coalesce(c.first_name,'')||' '||coalesce(c.last_name,'')),''), c.company, c.email, 'Lead') AS name,\n                       coalesce((c.custom->>'lead_score')::int, 0) AS score,\n                       (SELECT max(a.created_at) FROM crm.activities a\n                        WHERE a.org_id=:o AND a.contact_id=c.id AND a.direction='inbound') AS last_inbound\n                FROM crm.contacts c\n                WHERE c.org_id=:o AND c.assigned_to IS NULL AND coalesce(c.dnc,false)=false\n                  AND (\n                      coalesce((c.custom->>'lead_score')::int,0) >= 70\n                      OR EXISTS (\n                          SELECT 1 FROM crm.activities a\n                          WHERE a.org_id=:o AND a.contact_id=c.id AND a.direction='inbound'\n                            AND a.created_at > now() - interval '7 days'\n                      )\n                  )\n                ORDER BY coalesce((c.custom->>'lead_score')::int,0) DESC, last_inbound DESC NULLS LAST\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "lim": limit},
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def _cold_deals(
    db: AsyncSession, org_id: uuid.UUID, *, days: int = 14, limit: int = 5
) -> list[dict[str, Any]]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT o.id, coalesce(s.name,'?') AS stage, o.value,\n                       (SELECT max(a.created_at) FROM crm.activities a\n                        WHERE a.org_id=:o AND a.contact_id=o.contact_id) AS last_touch\n                FROM crm.opportunities o\n                LEFT JOIN crm.stages s ON s.id=o.stage_id\n                WHERE o.org_id=:o AND o.status='open'\n                  AND coalesce(\n                      (SELECT max(a.created_at) FROM crm.activities a\n                       WHERE a.org_id=:o AND a.contact_id=o.contact_id),\n                      o.created_at\n                  ) < now() - make_interval(days => :days)\n                ORDER BY last_touch NULLS FIRST\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "days": days, "lim": limit},
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def _at_risk_clients(db: AsyncSession, org_id: uuid.UUID, *, days: int = 14) -> list[str]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT o.name,\n                       (SELECT max(a.created_at) FROM crm.activities a WHERE a.org_id=o.id) AS last_act\n                FROM crm.organizations o\n                WHERE o.parent_org_id=:o\n                "
                ),
                {"o": str(org_id)},
            )
        )
        .mappings()
        .all()
    )
    out: list[str] = []
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    for r in rows:
        la = r["last_act"]
        if la is None or la < cutoff:
            out.append(
                f"{r['name']} (no activity {('ever' if la is None else la.strftime('%b %d'))})"
            )
    return out


async def operator_brief(
    db: AsyncSession, org_id: uuid.UUID, *, is_agency: bool = False, hot_limit: int = 5
) -> dict[str, Any]:
    assignee = await _default_assignee(db, org_id)
    hot = await _hot_unclaimed(db, org_id, limit=hot_limit)
    cold = await _cold_deals(db, org_id)
    at_risk = await _at_risk_clients(db, org_id) if is_agency else []
    claim_props = 0
    lines: list[str] = []
    if hot:
        lines.append(f"**🔥 {len(hot)} hot unclaimed lead(s)** - one-click claim below:")
        for h in hot:
            prop = None
            if assignee is not None:
                prop, _ = await create_capped_proposal(
                    db,
                    org_id,
                    agent=AGENT,
                    kind="assign",
                    title=f"Claim {h['name']} (score {h['score']})",
                    summary=f"Hot unclaimed lead **{h['name']}** (score {h['score']}). Approve to assign + alert.",
                    payload={"assign_to": str(assignee)},
                    provenance={"source": "operator_brief", "priority": int(h["score"])},
                    target_type="contact",
                    target_id=h["id"],
                    priority=int(h["score"]),
                )
            if prop is not None:
                claim_props += 1
            lines.append(
                f"• {h['name']} - score {h['score']}" + ("  ✅ claim queued" if prop else "")
            )
    if cold:
        lines.append(f"\n**🥶 {len(cold)} deal(s) going cold** (no touch in 14d):")
        for c in cold:
            val = f" - ${float(c['value']):,.0f}" if c["value"] is not None else ""
            lines.append(f"• {c['stage']}{val}")
    if at_risk:
        lines.append(f"\n**⚠️ {len(at_risk)} client(s) trending at-risk:** " + "; ".join(at_risk))
    if not lines:
        lines = ["All clear - no hot unclaimed leads, cold deals, or at-risk clients today. 🎉"]
    body = "📋 **Daily operator brief**\n\n" + "\n".join(lines)
    message_id = await post_agent_notice(
        db,
        org_id=org_id,
        channel="ai-proposals",
        author=AGENT,
        author_name="Operator Brief",
        body=body,
        meta={"operator_brief": True},
    )
    return {
        "org_id": str(org_id),
        "hot": len(hot),
        "claim_proposals": claim_props,
        "cold_deals": len(cold),
        "at_risk": len(at_risk),
        "posted": message_id is not None,
    }
