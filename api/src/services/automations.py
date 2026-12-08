from __future__ import annotations
import asyncio
import logging
import uuid
from typing import Any
from src.services import webhook_delivery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Tenant

logger = logging.getLogger(__name__)


async def _post(url: str, payload: dict[str, Any], key: str | None) -> None:
    try:
        resp = await webhook_delivery.deliver(url, payload, key)
        if resp.status_code >= 400:
            logger.warning("automations.emit.http_%s", resp.status_code)
    except Exception as exc:
        logger.warning("automations.emit.failed type=%s", type(exc).__name__)


def _enqueue_rules_after_commit(
    db: AsyncSession, org_id: str, event: str, data: dict[str, Any]
) -> None:
    from sqlalchemy import event as sa_event
    from src.tasks.automations import run_rules_task

    payload = (org_id, event, data)

    def _do_enqueue(countdown: int, queued: list[tuple[str, str, dict[str, Any]]]) -> None:
        for payload_org, payload_event, payload_data in queued:
            try:
                run_rules_task.apply_async(
                    args=[payload_org, payload_event, payload_data], countdown=countdown
                )
            except Exception as exc:
                logger.warning("automations.enqueue_failed %s", str(exc)[:200])

    try:
        sync_session = db.sync_session
        if not sync_session.info.get("automations_enqueue_listener"):

            def _after_commit(session: Any) -> None:
                queued = list(session.info.get("automations_enqueue") or [])
                session.info["automations_enqueue"] = []
                for payload_org, payload_event, payload_data in queued:
                    try:
                        run_rules_task.apply_async(
                            args=[payload_org, payload_event, payload_data], countdown=1
                        )
                    except Exception as exc:
                        logger.warning("automations.enqueue_failed %s", str(exc)[:200])

            sa_event.listen(sync_session, "after_commit", _after_commit)
            sync_session.info["automations_enqueue_listener"] = True
        queue = sync_session.info.setdefault("automations_enqueue", [])
        queue.append(payload)
    except Exception as exc:
        logger.warning("automations.after_commit_hook_failed %s", str(exc)[:200])
        _do_enqueue(2, [payload])


async def emit_event(
    db: AsyncSession, *, org_id: uuid.UUID, event: str, data: dict[str, Any]
) -> None:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if not tenant:
        return
    automations = (tenant.agent_config or {}).get("automations") or {}
    try:
        from src.services.push import PUSH_EVENTS, notify_org

        if event in PUSH_EVENTS:
            await notify_org(db, org_id=org_id, event=event, data=data)
    except Exception as exc:
        logger.warning("push.emit_failed %s", str(exc)[:200])
    if event == "lead_created":
        contact_id = (data or {}).get("contact_id")
        if contact_id:
            try:
                from src.tasks.connectors import push_lead_to_jobber

                push_lead_to_jobber.apply_async(args=[str(org_id), str(contact_id)], countdown=2)
            except Exception as exc:
                logger.warning("connectors.push_enqueue_failed %s", str(exc)[:200])
    if event in ("appointment_booked", "appointment_rescheduled", "appointment_canceled"):
        booking_id = (data or {}).get("uid")
        if booking_id:
            try:
                from src.tasks.connectors import push_booking_to_jobber

                mode = "delete" if event == "appointment_canceled" else "upsert"
                push_booking_to_jobber.apply_async(
                    args=[str(org_id), str(booking_id), mode], countdown=2
                )
            except Exception as exc:
                logger.warning("connectors.booking_writeback_enqueue_failed %s", str(exc)[:200])
    if automations.get("rules") or automations.get("workflows"):
        _enqueue_rules_after_commit(db, str(org_id), event, data)
    url = (automations.get("webhook_url") or "").strip()
    if not url:
        return
    payload = {"event": event, "location_id": tenant.location_id, "data": data}
    key = await webhook_delivery.signing_key(db, org_id)
    asyncio.ensure_future(_post(url, payload, key))
