from __future__ import annotations
import asyncio
import logging
from src.core.database import get_db_context
from src.services.outcome_tracking import (
    AGENCY_ORG_ID,
    backfill_opp_owners,
)
from src.worker import celery_app

logger = logging.getLogger(__name__)


async def _reconcile() -> dict:
    async with get_db_context(rls_org_id=AGENCY_ORG_ID) as db:
        owners = await backfill_opp_owners(db, org_id=AGENCY_ORG_ID)
    logger.info(
        "outcomes.reconcile owners_assigned=%s",
        owners.get("assigned"),
    )
    return {"owners": owners}


@celery_app.task(name="outcomes.reconcile")
def reconcile_task() -> dict:
    return asyncio.run(_reconcile())
