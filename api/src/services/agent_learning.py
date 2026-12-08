from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.agent_memory import write_episode_for_opportunity

log = logging.getLogger(__name__)
CLOSED_STATUSES = ("won", "lost")


async def harvest_recent_outcomes(
    db: AsyncSession, org_id: uuid.UUID, *, days: int = 30, limit: int = 50
) -> dict[str, Any]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT o.id\n                FROM crm.opportunities o\n                WHERE o.org_id = :o\n                  AND o.status = ANY(:statuses)\n                  AND o.updated_at > now() - make_interval(days => :days)\n                  AND NOT EXISTS (\n                      SELECT 1 FROM crm.playbook_episodes pe WHERE pe.opportunity_id = o.id\n                  )\n                ORDER BY o.updated_at DESC\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "statuses": list(CLOSED_STATUSES), "days": days, "lim": limit},
            )
        )
        .scalars()
        .all()
    )
    written = 0
    for opp_id in rows:
        try:
            ep = await write_episode_for_opportunity(db, org_id, opp_id)
            if ep:
                written += 1
        except Exception:
            log.exception("harvest_recent_outcomes failed opp=%s", opp_id)
    return {"org_id": str(org_id), "closed_without_episode": len(rows), "episodes_written": written}
