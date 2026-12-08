from __future__ import annotations
from src.core.config import settings as product_settings
import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any
from sqlalchemy import select, text
from src.connectors import REGISTRY
from src.connectors.base import ConnectorError
from src.connectors.jobber import JobberConnector
from src.connectors.jobber_push import delete_booking_visit, push_booking_visit, push_lead
from src.connectors.leases import SYNC_LEASE_SECONDS, run_exclusive
from src.connectors.models import ConnectorAccount
from src.connectors.quickbooks import QuickBooksConnector
from src.core.database import get_async_session_factory
from src.core.models.scheduling import Booking
from src.worker import celery_app

logger = logging.getLogger(__name__)
PROVIDER = "jobber"
QBO_PROVIDER = "quickbooks"


async def _push(org_id: str, contact_id: str) -> dict:
    factory = get_async_session_factory(system="connectors")
    async with factory() as db:
        result = await push_lead(db, org_id=uuid.UUID(org_id), contact_id=uuid.UUID(contact_id))
        await db.commit()
        if result.get("error"):
            logger.warning("connectors.push_lead org=%s contact=%s %s", org_id, contact_id, result)
        else:
            logger.info("connectors.push_lead org=%s contact=%s %s", org_id, contact_id, result)
        return result


@celery_app.task(name="connectors.push_lead_to_jobber")
def push_lead_to_jobber(org_id: str, contact_id: str) -> dict:
    try:
        return asyncio.run(_push(org_id, contact_id))
    except Exception as exc:
        logger.warning("connectors.push_lead.error %s", str(exc)[:200])
        return {"error": "exception", "detail": str(exc)[:200]}


async def _push_booking(org_id: str, booking_id: str, mode: str) -> dict:
    factory = get_async_session_factory(system="connectors")
    async with factory() as db:
        booking = (
            await db.execute(
                select(Booking).where(
                    Booking.org_id == uuid.UUID(org_id), Booking.id == uuid.UUID(booking_id)
                )
            )
        ).scalar_one_or_none()
        if booking is None:
            return {"skipped": "booking_not_found"}
        meta = dict(booking.meta or {})
        existing_visit = meta.get("jobber_visit_id")
        if mode == "delete":
            result = await delete_booking_visit(
                db, org_id=uuid.UUID(org_id), visit_id=existing_visit
            )
            if result.get("deleted"):
                meta.pop("jobber_visit_id", None)
                meta.pop("jobber_job_id", None)
                booking.meta = meta
                await db.flush()
            await db.commit()
            return result
        if booking.contact_id is None:
            return {"skipped": "no_contact"}
        result = await push_booking_visit(
            db,
            org_id=uuid.UUID(org_id),
            contact_id=booking.contact_id,
            start_utc=booking.start_utc,
            end_utc=booking.end_utc,
            title=booking.title or f"{product_settings.app_name} booking",
            existing_visit_id=existing_visit,
        )
        vid = result.get("jobber_visit_id")
        if vid and vid != existing_visit:
            meta["jobber_visit_id"] = vid
            if result.get("jobber_job_id"):
                meta["jobber_job_id"] = result["jobber_job_id"]
            booking.meta = meta
            await db.flush()
        await db.commit()
        return result


@celery_app.task(name="connectors.push_booking_to_jobber")
def push_booking_to_jobber(org_id: str, booking_id: str, mode: str = "upsert") -> dict:
    try:
        result = asyncio.run(_push_booking(org_id, booking_id, mode))
        logger.info(
            "connectors.push_booking org=%s booking=%s mode=%s %s", org_id, booking_id, mode, result
        )
        return result
    except Exception as exc:
        logger.warning("connectors.push_booking.error %s", str(exc)[:200])
        return {"error": "exception", "detail": str(exc)[:200]}


async def _reconcile_all() -> dict:
    factory = get_async_session_factory(system="connectors")
    summary: dict[str, int] = {"orgs": 0, "ok": 0, "errors": 0, "skipped": 0}
    async with factory() as db:
        accts = (
            (
                await db.execute(
                    select(ConnectorAccount).where(ConnectorAccount.provider == PROVIDER)
                )
            )
            .scalars()
            .all()
        )
        grouped: dict[uuid.UUID, list[uuid.UUID]] = {}
        for acct in accts:
            if not acct.access_token:
                continue
            grouped.setdefault(acct.org_id, []).append(acct.id)
    for org_id, account_ids in grouped.items():
        summary["orgs"] += 1
        for account_id in account_ids:
            owner = f"reconcile_jobber:{uuid.uuid4()}"
            key = {"org_id": org_id, "account_id": account_id, "kind": "reconcile_jobber"}

            async def _run(session, *, _org_id=org_id):
                connector = JobberConnector(_org_id, session)
                return await connector.reconcile()

            try:
                outcome = await run_exclusive(
                    factory, "connector_sync_runs", key, owner, SYNC_LEASE_SECONDS, _run
                )
            except Exception as exc:
                summary["errors"] += 1
                logger.warning(
                    "connectors.reconcile_jobber.unexpected org=%s %s", org_id, str(exc)[:200]
                )
                continue
            if outcome == "ok":
                summary["ok"] += 1
            elif outcome == "skipped":
                summary["skipped"] += 1
            else:
                summary["errors"] += 1
    return summary


@celery_app.task(name="connectors.reconcile_jobber")
def reconcile_jobber() -> dict:
    try:
        result = asyncio.run(_reconcile_all())
        logger.info("connectors.reconcile_jobber %s", result)
        return result
    except Exception as exc:
        logger.warning("connectors.reconcile_jobber.error %s", str(exc)[:200])
        return {"error": "exception"}


async def _sync_all_quickbooks() -> dict:
    factory = get_async_session_factory(system="connectors")
    summary: dict[str, int] = {"orgs": 0, "ok": 0, "errors": 0, "revenue_rows": 0}
    async with factory() as db:
        accts = (
            (
                await db.execute(
                    select(ConnectorAccount)
                    .where(ConnectorAccount.provider == QBO_PROVIDER)
                    .order_by(ConnectorAccount.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        org_ids = [a.org_id for a in accts if a.access_token]
    for org_id in org_ids:
        summary["orgs"] += 1
        async with factory() as db:
            try:
                connector = QuickBooksConnector(org_id, db)
                result = await connector.sync()
                await db.commit()
                summary["ok"] += 1
                summary["revenue_rows"] += result.opportunities_upserted
            except ConnectorError as exc:
                summary["errors"] += 1
                logger.warning("connectors.sync_quickbooks org=%s %s", org_id, str(exc)[:200])
            except Exception as exc:
                summary["errors"] += 1
                logger.warning(
                    "connectors.sync_quickbooks.unexpected org=%s %s", org_id, str(exc)[:200]
                )
    return summary


@celery_app.task(name="connectors.sync_quickbooks")
def sync_quickbooks() -> dict:
    try:
        result = asyncio.run(_sync_all_quickbooks())
        logger.info("connectors.sync_quickbooks %s", result)
        return result
    except Exception as exc:
        logger.warning("connectors.sync_quickbooks.error %s", str(exc)[:200])
        return {"error": "exception"}


async def _health_check_all() -> dict:
    factory = get_async_session_factory(system="connectors")
    summary: dict[str, int] = {"checked": 0, "healthy": 0, "error": 0}
    async with factory() as db:
        accts = (await db.execute(select(ConnectorAccount))).scalars().all()
        targets = [(a.org_id, a.provider) for a in accts if a.access_token]
    for org_id, provider in targets:
        cls = REGISTRY.get(provider)
        if cls is None:
            continue
        summary["checked"] += 1
        async with factory() as db:
            try:
                ok, detail = await cls(org_id, db).health_check()
                await db.commit()
                summary["healthy" if ok else "error"] += 1
                if not ok:
                    logger.warning(
                        "connectors.health %s org=%s DEAD -> %s", provider, org_id, detail[:200]
                    )
            except Exception as exc:
                summary["error"] += 1
                logger.warning(
                    "connectors.health.unexpected %s org=%s %s", provider, org_id, str(exc)[:200]
                )
    return summary


@celery_app.task(name="connectors.health_check_all")
def health_check_all() -> dict:
    try:
        result = asyncio.run(_health_check_all())
        logger.info("connectors.health_check_all %s", result)
        return result
    except Exception as exc:
        logger.warning("connectors.health_check_all.error %s", str(exc)[:200])
        return {"error": "exception"}


CONNECTOR_PAYLOAD_RETENTION_DAYS = 30
MINIMIZE_BATCH_ROWS = 500


async def _minimize_webhook_payloads() -> dict:
    factory = get_async_session_factory(system="connectors")
    minimized = 0
    async with factory() as db:
        while True:
            result = await db.execute(
                text(
                    "\n                WITH due AS (\n                    SELECT id\n                    FROM crm.connector_webhook_events\n                    WHERE retention_until < now()\n                      AND minimized_at IS NULL\n                      AND payload IS NOT NULL\n                    LIMIT :batch\n                )\n                UPDATE crm.connector_webhook_events AS e\n                    SET payload = NULL, minimized_at = now()\n                    FROM due\n                    WHERE e.id = due.id\n                RETURNING e.id\n                    "
                ),
                {"batch": MINIMIZE_BATCH_ROWS},
            )
            n = len(result.fetchall())
            minimized += n
            await db.commit()
            if n < MINIMIZE_BATCH_ROWS:
                break
    return {"minimized": minimized}


@celery_app.task(name="connectors.minimize_webhook_payloads")
def minimize_webhook_payloads() -> dict:
    try:
        result = asyncio.run(_minimize_webhook_payloads())
        logger.info("connectors.minimize_webhook_payloads %s", result)
        return result
    except Exception as exc:
        logger.warning("connectors.minimize_webhook_payloads.error %s", str(exc)[:200])
        return {"error": "exception"}


EVENT_RETRY_BATCH = 50
RETRY_OUTCOMES = ("done", "rescheduled", "terminal", "skipped")
RETRY_SUMMARY_KEYS = ("selected", "replayed", "done", "rescheduled", "terminal", "skipped")
_DUE_ORG_SQL = "\nSELECT DISTINCT org_id\nFROM crm.connector_webhook_events\nWHERE status = 'error'\n  AND next_attempt_at IS NOT NULL\n  AND next_attempt_at <= now()\n  AND attempts < :max_attempts\n  AND org_id IS NOT NULL\n"
_DUE_EVENT_SQL = "\nSELECT id\nFROM crm.connector_webhook_events\nWHERE org_id = :org_id\n  AND status = 'error'\n  AND next_attempt_at IS NOT NULL\n  AND next_attempt_at <= now()\n  AND attempts < :max_attempts\nORDER BY next_attempt_at\nLIMIT :batch\n"
_EVENT_ATTEMPTS_SQL = (
    "\nSELECT attempts\nFROM crm.connector_webhook_events\nWHERE id = :id AND org_id = :org_id\n"
)
_SETTLE_DONE_SQL = "\nUPDATE crm.connector_webhook_events\nSET status = 'done', processed_at = now()\nWHERE id = :id AND org_id = :org_id\n"
_SETTLE_ERROR_SQL = "\nUPDATE crm.connector_webhook_events\nSET status = 'error', error = :error\nWHERE id = :id AND org_id = :org_id\n"
_SETTLE_UNEXPECTED_SQL = "\nUPDATE crm.connector_webhook_events\nSET status = 'error',\n    error = :error,\n    attempts = :attempts,\n    lease_owner = NULL,\n    lease_until = NULL,\n    next_attempt_at = :next_attempt_at\nWHERE id = :id AND org_id = :org_id\n  AND status = 'error'\n  AND attempts = :expected_attempts\n"


async def _event_attempts(db, org_id: uuid.UUID, event_id: uuid.UUID) -> int:
    row = (
        await db.execute(text(_EVENT_ATTEMPTS_SQL), {"id": str(event_id), "org_id": str(org_id)})
    ).first()
    return int(row[0]) if row is not None else 0


async def _settle_unexpected(
    factory, org_id: uuid.UUID, event_id: uuid.UUID, exc: BaseException, expected_attempts: int
) -> str:
    from src.connectors.jobber_webhook import MAX_EVENT_ATTEMPTS, backoff_for, now_utc

    attempts = int(expected_attempts) + 1
    terminal = attempts >= MAX_EVENT_ATTEMPTS
    err = f"unexpected: {str(exc)[:440]}"
    if terminal:
        err = f"retries_exhausted({MAX_EVENT_ATTEMPTS}): {err}"
    next_at = None if terminal else now_utc() + timedelta(seconds=backoff_for(attempts))
    async with factory() as db:
        result = await db.execute(
            text(_SETTLE_UNEXPECTED_SQL),
            {
                "id": str(event_id),
                "org_id": str(org_id),
                "error": err[:500],
                "attempts": attempts,
                "expected_attempts": int(expected_attempts),
                "next_attempt_at": next_at,
            },
        )
        await db.commit()
    if (result.rowcount or 0) == 0:
        logger.info(
            "connectors.retry_webhook_events.settle_refused org=%s event=%s", org_id, event_id
        )
        return "skipped"
    return "terminal" if terminal else "rescheduled"


async def _retry_one_event(factory, org_id: uuid.UUID, event_id: uuid.UUID) -> tuple[str, bool]:
    from src.connectors.jobber_webhook import (
        MAX_EVENT_ATTEMPTS,
        EventBusy,
        EventNotDue,
        apply_event,
    )
    from src.connectors.models import ConnectorWebhookEvent
    from src.connectors.replay import event_from_ledger

    claim: dict[str, Any] = {}
    attempts_before = 0
    try:
        async with factory() as db:
            row = (
                (
                    await db.execute(
                        select(ConnectorWebhookEvent).where(
                            ConnectorWebhookEvent.id == event_id,
                            ConnectorWebhookEvent.org_id == org_id,
                        )
                    )
                )
                .scalars()
                .first()
            )
            if row is None:
                await db.rollback()
                return ("skipped", False)
            attempts_before = int(row.attempts or 0)
            event = event_from_ledger(row)
            try:
                await apply_event(
                    db, org_id=org_id, event=event, ledger=row, scheduled=True, claim_out=claim
                )
            except (EventNotDue, EventBusy):
                await db.rollback()
                return ("skipped", False)
            except ConnectorError as exc:
                if not claim.get("id"):
                    await db.rollback()
                    return ("skipped", False)
                attempts = await _event_attempts(db, org_id, event_id)
                err = str(exc)[:500]
                exhausted = attempts >= MAX_EVENT_ATTEMPTS
                if exhausted:
                    err = f"retries_exhausted({MAX_EVENT_ATTEMPTS}): {err}"[:500]
                await db.execute(
                    text(_SETTLE_ERROR_SQL),
                    {"id": str(event_id), "org_id": str(org_id), "error": err},
                )
                await db.commit()
                return ("terminal" if exhausted else "rescheduled", True)
            await db.execute(text(_SETTLE_DONE_SQL), {"id": str(event_id), "org_id": str(org_id)})
            await db.commit()
            return ("done", True)
    except Exception as exc:
        body_ran = bool(claim.get("id"))
        logger.warning(
            "connectors.retry_webhook_events.unexpected org=%s event=%s claimed=%s %s",
            org_id,
            event_id,
            body_ran,
            str(exc)[:200],
        )
        if not body_ran:
            return ("skipped", False)
        try:
            outcome = await _settle_unexpected(factory, org_id, event_id, exc, attempts_before)
        except Exception as settle_exc:
            logger.warning(
                "connectors.retry_webhook_events.settle_failed org=%s event=%s %s",
                org_id,
                event_id,
                str(settle_exc)[:200],
            )
            outcome = "skipped"
        return (outcome, True)


def _tally(summary: dict, outcome: str, replayed: bool) -> None:
    key = outcome if outcome in RETRY_OUTCOMES else "skipped"
    summary[key] = int(summary.get(key) or 0) + 1
    if replayed:
        summary["replayed"] = int(summary.get("replayed") or 0) + 1


async def _retry_org_events(org_id: uuid.UUID) -> dict:
    from src.connectors.jobber_webhook import MAX_EVENT_ATTEMPTS

    factory = get_async_session_factory(system="connectors")
    summary: dict[str, int] = {key: 0 for key in RETRY_SUMMARY_KEYS}
    async with factory() as db:
        rows = (
            await db.execute(
                text(_DUE_EVENT_SQL),
                {
                    "org_id": str(org_id),
                    "max_attempts": MAX_EVENT_ATTEMPTS,
                    "batch": EVENT_RETRY_BATCH,
                },
            )
        ).fetchall()
        await db.commit()
    ids = [row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0])) for row in rows]
    summary["selected"] = len(ids)
    for event_id in ids:
        replayed = False
        try:
            outcome, replayed = await _retry_one_event(factory, org_id, event_id)
        except Exception as exc:
            logger.warning(
                "connectors.retry_webhook_events.event_failed org=%s event=%s %s",
                org_id,
                event_id,
                str(exc)[:200],
            )
            outcome = "skipped"
        _tally(summary, outcome, replayed)
    return summary


async def _retry_webhook_events() -> dict:
    from src.connectors.jobber_webhook import MAX_EVENT_ATTEMPTS

    factory = get_async_session_factory(system="connectors")
    summary: dict[str, int] = {"orgs": 0}
    summary.update({key: 0 for key in RETRY_SUMMARY_KEYS})
    async with factory() as db:
        rows = (
            await db.execute(text(_DUE_ORG_SQL), {"max_attempts": MAX_EVENT_ATTEMPTS})
        ).fetchall()
        await db.commit()
    org_ids = [
        row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0]))
        for row in rows
        if row[0] is not None
    ]
    for org_id in org_ids:
        summary["orgs"] += 1
        one = await _retry_org_events(org_id)
        for key in RETRY_SUMMARY_KEYS:
            summary[key] += int(one.get(key) or 0)
    return summary


@celery_app.task(name="connectors.retry_webhook_events")
def retry_webhook_events() -> dict:
    try:
        result = asyncio.run(_retry_webhook_events())
        logger.info("connectors.retry_webhook_events %s", result)
        return result
    except Exception as exc:
        logger.warning("connectors.retry_webhook_events.error %s", str(exc)[:200])
        return {"error": "exception"}
