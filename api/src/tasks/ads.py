from __future__ import annotations
import asyncio
import logging
import uuid
from src.core.database import get_async_session_factory
from src.services.ads.launcher import run_launch
from src.services.ads.social import publish_due_posts
from src.worker import celery_app

logger = logging.getLogger(__name__)


async def _run_launch(launch_id: str) -> dict:
    factory = get_async_session_factory(system="ads")
    async with factory() as db:
        launch = await run_launch(db, uuid.UUID(launch_id))
        await db.commit()
        return {"launch_id": launch_id, "status": launch.status, "error": launch.error}


@celery_app.task(name="ads.run_launch")
def run_launch_task(launch_id: str) -> dict:
    try:
        return asyncio.run(_run_launch(launch_id))
    except Exception as exc:
        logger.exception("ads.run_launch failed for %s: %s", launch_id, exc)
        return {"launch_id": launch_id, "status": "failed", "error": str(exc)}


async def _publish_social() -> dict:
    factory = get_async_session_factory(system="ads")
    async with factory() as db:
        result = await publish_due_posts(db)
        await db.commit()
        return result


@celery_app.task(name="ads.publish_social_due")
def publish_social_due() -> dict:
    try:
        return asyncio.run(_publish_social())
    except Exception as exc:
        logger.exception("ads.publish_social_due failed: %s", exc)
        return {"posted": 0, "failed": 0, "skipped": 0, "error": str(exc)}
