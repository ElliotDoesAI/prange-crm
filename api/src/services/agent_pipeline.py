from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.agent_governance import AgentProposal
from src.services.agent_governance import create_proposal

log = logging.getLogger(__name__)
AGENT = "agent:pipeline"


async def _stage_ids(
    db: AsyncSession, org_id: uuid.UUID, pipeline_like: str = "sales"
) -> dict[str, Any]:
    row = (
        await db.execute(
            text(
                "SELECT p.id FROM crm.pipelines p WHERE p.org_id=:o AND p.name ILIKE :n ORDER BY p.created_at LIMIT 1"
            ),
            {"o": str(org_id), "n": f"%{pipeline_like}%"},
        )
    ).scalar()
    if not row:
        return {}
    stages = (
        await db.execute(
            text("SELECT name, id FROM crm.stages WHERE pipeline_id=:p"), {"p": str(row)}
        )
    ).all()
    return {"pipeline_id": row, "stages": {n: i for n, i in stages}}


async def propose_reengagements(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    days: int = 21,
    limit: int = 25,
    channel: str = "ai-proposals",
) -> list[AgentProposal]:
    sids = await _stage_ids(db, org_id)
    stages = sids.get("stages") or {}
    ni, eng = (stages.get("Not Interested"), stages.get("Engaged"))
    if not ni or not eng:
        log.info("propose_reengagements: Not Interested / Engaged stages not found for %s", org_id)
        return []
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT ON (o.id) o.id AS opp_id, o.contact_id,\n                       a.id AS activity_id, a.created_at AS replied_at, a.body\n                FROM crm.opportunities o\n                JOIN crm.activities a\n                  ON a.contact_id=o.contact_id AND a.org_id=o.org_id\n                WHERE o.org_id=:o AND o.status='open' AND o.stage_id=:ni\n                  AND a.direction='inbound'\n                  AND a.created_at > now() - make_interval(days => :days)\n                ORDER BY o.id, a.created_at DESC\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "ni": str(ni), "days": days, "lim": limit},
            )
        )
        .mappings()
        .all()
    )
    out: list[AgentProposal] = []
    for r in rows:
        existing = (
            await db.execute(
                select(AgentProposal.id).where(
                    AgentProposal.org_id == org_id,
                    AgentProposal.target_id == r["opp_id"],
                    AgentProposal.kind == "stage_move",
                    AgentProposal.status == "pending",
                )
            )
        ).scalar()
        if existing:
            continue
        snippet = (r["body"] or "").replace("\n", " ").strip()[:140]
        replied = r["replied_at"].strftime("%b %d") if r["replied_at"] else "recently"
        prop = await create_proposal(
            db,
            org_id=org_id,
            agent=AGENT,
            kind="stage_move",
            title="Re-engage: Not Interested → Engaged",
            summary=f"This opportunity is in **Not Interested**, but the contact replied {replied}"
            + (f': "{snippet}"' if snippet else "")
            + ". They're re-engaged - propose moving back to **Engaged**.",
            payload={
                "opportunity_id": str(r["opp_id"]),
                "to_stage_id": str(eng),
                "to_stage_name": "Engaged",
                "from_stage_name": "Not Interested",
            },
            provenance={
                "source": "inbound_reply",
                "activity_id": str(r["activity_id"]),
                "replied_at": r["replied_at"].isoformat() if r["replied_at"] else None,
                "quote": snippet,
            },
            target_type="opportunity",
            target_id=r["opp_id"],
            channel=channel,
        )
        out.append(prop)
    return out
