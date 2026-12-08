from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_async_session_factory
from src.core.models.automation import ScheduledAction
from src.core.models.onboarding import OnboardingIntake
from src.core.models.organization import Organization
from src.services.automations import emit_event
from src.services.onboarding_settings import merged_onboarding_settings
from src.worker import celery_app

logger = logging.getLogger(__name__)
REMINDER_KEY = "onboarding:reminder"


async def _arm_reminder_row(db: AsyncSession, org_id, cadence_hours: int) -> None:
    run_at = datetime.now(timezone.utc) + timedelta(hours=cadence_hours)
    action = {"type": "noop", "_marker": "onboarding_reminder"}
    existing = (
        await db.execute(
            select(ScheduledAction).where(
                ScheduledAction.org_id == org_id,
                ScheduledAction.dedupe_key == REMINDER_KEY,
                ScheduledAction.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.run_at = run_at
        existing.action = action
        await db.flush()
        return
    db.add(
        ScheduledAction(
            org_id=org_id,
            run_at=run_at,
            action=action,
            dedupe_key=REMINDER_KEY,
            rule_key="onboarding.nudge",
        )
    )
    await db.flush()


async def _nudge_due() -> dict:
    factory = get_async_session_factory(system="onboarding")
    nudged = 0
    async with factory() as db:
        rows = (
            await db.execute(
                select(OnboardingIntake.org_id, Organization.settings)
                .join(Organization, Organization.id == OnboardingIntake.org_id)
                .where(OnboardingIntake.submitted.is_(False))
            )
        ).all()
        for org_id, org_settings in rows:
            try:
                nudge_cfg = merged_onboarding_settings(org_settings)["nudges"]
                if not nudge_cfg.get("enabled", True):
                    continue
                cadence_hours = int(nudge_cfg.get("cadence_hours") or 24)
                await emit_event(
                    db, org_id=org_id, event="onboarding_reminder_due", data={"org_id": str(org_id)}
                )
                await _arm_reminder_row(db, org_id, cadence_hours)
                nudged += 1
            except Exception as exc:
                logger.warning("onboarding.nudge.failed org=%s %s", org_id, str(exc)[:160])
        await db.execute(
            text(
                "\n                UPDATE crm.scheduled_actions sa\n                   SET status = 'canceled', updated_at = NOW()\n                  FROM crm.onboarding_intake oi\n                 WHERE sa.org_id = oi.org_id\n                   AND sa.dedupe_key = :key\n                   AND sa.status = 'pending'\n                   AND oi.submitted = true\n                "
            ),
            {"key": REMINDER_KEY},
        )
        await db.commit()
    logger.info("onboarding.nudge nudged=%s", nudged)
    return {"nudged": nudged}


@celery_app.task(name="onboarding.nudge_due")
def nudge_due_task() -> dict:
    return asyncio.run(_nudge_due())
