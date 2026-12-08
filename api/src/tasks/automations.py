from __future__ import annotations
import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from src.core.database import get_async_session_factory
from src.core.models.automation import ScheduledAction
from src.core.models.crm import Contact, Tenant
from src.services.automation_actions import (
    apply_receipt_recovery,
    bind_receipt_context,
    execute_action,
    has_unstamped_current,
    receipts_ready,
    reset_receipt_context,
    run_rules_for_event,
)
from src.services.workflow_engine import (
    DEFERRED_ACTION_RETRY_HOURS,
    RESUME_MARKER,
    resume_workflow,
    run_workflows_for_event,
)
from src.worker import celery_app

logger = logging.getLogger(__name__)
DUE_BATCH_SIZE = 50
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 60
LEASE_SECONDS = 120
ATTEMPT_HISTORY_MAX = 10


async def _run(org_id: str, event: str, data: dict) -> dict:
    factory = get_async_session_factory(system="automations")
    async with factory() as db:
        tenant = (
            await db.execute(select(Tenant).where(Tenant.org_id == uuid.UUID(org_id)))
        ).scalar_one_or_none()
        if tenant is None:
            logger.warning(
                "automations.run_rules.skipped reason=no_tenant org=%s event=%s", org_id, event
            )
            return {"skipped": "no tenant"}
        result = await run_rules_for_event(db, tenant=tenant, event=event, data=data)
        wf_result = await run_workflows_for_event(db, tenant=tenant, event=event, data=data)
        await db.commit()
        logger.info(
            "automations.run_rules org=%s event=%s rules=%s workflows=%s",
            org_id,
            event,
            result,
            wf_result,
        )
        return {"rules": result, "workflows": wf_result}


@celery_app.task(name="automations.run_rules", bind=True, max_retries=1, default_retry_delay=10)
def run_rules_task(self, org_id: str, event: str, data: dict) -> dict:
    try:
        return asyncio.run(_run(org_id, event, data))
    except Exception as exc:
        logger.warning(
            "automations.run_rules.task_error org=%s event=%s retries=%s err=%s",
            org_id,
            event,
            self.request.retries,
            str(exc)[:200],
        )
        raise self.retry(exc=exc)


def _history_sql() -> str:
    _ = ATTEMPT_HISTORY_MAX
    return "\n        attempt_history = COALESCE(attempt_history, '[]'::jsonb)\n            || jsonb_build_array(jsonb_build_object(\n                'n', :n, 'at', now(), 'error', CAST(:hist_err AS text)\n            ))\n    "


async def _reap_expired(db) -> int:
    """Return expired running rows to pending (or failed if attempts exhausted)."""
    now = datetime.now(timezone.utc)
    org_ids = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT org_id\n                FROM crm.scheduled_actions\n                WHERE status = 'running' AND leased_until < :now\n                ORDER BY org_id\n                "
                ),
                {"now": now},
            )
        )
        .scalars()
        .all()
    )
    reaped = 0
    for org_id in org_ids:
        locked = (
            await db.execute(
                text(
                    "\n                    SELECT id, org_id, attempts\n                    FROM crm.scheduled_actions\n                    WHERE org_id = :org\n                      AND status = 'running'\n                      AND leased_until < :now\n                    ORDER BY leased_until\n                    LIMIT :cap\n                    FOR UPDATE SKIP LOCKED\n                    "
                ),
                {"org": org_id, "now": now, "cap": DUE_BATCH_SIZE},
            )
        ).fetchall()
        for locked_row in locked:
            new_status = "failed" if (locked_row.attempts or 0) >= MAX_ATTEMPTS else "pending"
            result = await db.execute(
                text(
                    f"\n                    UPDATE crm.scheduled_actions\n                    SET status = :st,\n                        last_error = 'lease_expired',\n                        claimed_at = NULL,\n                        leased_until = NULL,\n                        {_history_sql()},\n                        updated_at = now()\n                    WHERE id = :id AND org_id = :org AND status = 'running' AND attempts = :n\n                    RETURNING id\n                    "
                ),
                {
                    "st": new_status,
                    "id": locked_row.id,
                    "org": org_id,
                    "n": locked_row.attempts,
                    "hist_err": "lease_expired",
                },
            )
            if result.first() is not None:
                reaped += 1
    await db.commit()
    return reaped


async def _claim_due(db, limit: int = DUE_BATCH_SIZE) -> list[ScheduledAction]:
    now = datetime.now(timezone.utc)
    org_ids = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT org_id\n                FROM crm.scheduled_actions\n                WHERE status = 'pending' AND run_at <= :now\n                ORDER BY org_id\n                "
                ),
                {"now": now},
            )
        )
        .scalars()
        .all()
    )
    claimed: list[ScheduledAction] = []
    remaining = limit
    for org_id in org_ids:
        if remaining <= 0:
            break
        rows = (
            (
                await db.execute(
                    select(ScheduledAction)
                    .where(
                        ScheduledAction.org_id == org_id,
                        ScheduledAction.status == "pending",
                        ScheduledAction.run_at <= now,
                    )
                    .order_by(ScheduledAction.run_at)
                    .limit(remaining)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            taken = (
                (
                    await db.execute(
                        text(
                            "\n                        UPDATE crm.scheduled_actions\n                        SET status = 'running',\n                            attempts = attempts + 1,\n                            claimed_at = now(),\n                            leased_until = now() + CAST(:lease AS int) * INTERVAL '1 second',\n                            updated_at = now()\n                        WHERE id = :id AND org_id = :org AND status = 'pending'\n                        RETURNING id, attempts\n                        "
                        ),
                        {"id": row.id, "org": org_id, "lease": LEASE_SECONDS},
                    )
                )
                .mappings()
                .first()
            )
            if taken is None:
                continue
            row.status = "running"
            row.attempts = taken["attempts"]
            claimed.append(row)
        remaining = limit - len(claimed)
    await db.commit()
    return claimed


async def _take(db, row_id, org_id, attempts) -> bool:
    result = await db.execute(
        text(
            "\n            UPDATE crm.scheduled_actions\n            SET leased_until = now() + CAST(:lease AS int) * INTERVAL '1 second',\n                updated_at = now()\n            WHERE id = :id AND org_id = :org AND status = 'running' AND attempts = :n\n            RETURNING id\n            "
        ),
        {"id": row_id, "org": org_id, "n": attempts, "lease": LEASE_SECONDS},
    )
    ok = result.first() is not None
    await db.commit()
    return bool(ok)


async def _execute_one(db, row: ScheduledAction) -> None:
    row_id, org_id, contact_id = (row.id, row.org_id, row.contact_id)
    attempts, rule_key = (row.attempts or 0, row.rule_key)
    action = dict(row.action or {})
    event = action.pop("_event", "scheduled")
    data = action.pop("_data", {}) or {}
    taken = await _take(db, row_id, org_id, attempts)
    if not taken:
        return

    async def _settle(
        status: str, error: str | None, retry_at=None, *, history: bool = False
    ) -> None:
        sets = [
            "status = :status",
            "last_error = :error",
            "claimed_at = NULL",
            "leased_until = NULL",
            "updated_at = now()",
        ]
        params: dict = {
            "status": status,
            "error": error,
            "id": row_id,
            "org": org_id,
            "n": attempts,
        }
        if retry_at is not None:
            sets.append("run_at = :retry_at")
            params["retry_at"] = retry_at
        if history:
            sets.append(_history_sql())
            params["hist_err"] = (error or "")[:500]
        result = await db.execute(
            text(
                f"\n                UPDATE crm.scheduled_actions\n                SET {', '.join(sets)}\n                WHERE id = :id AND org_id = :org AND status = 'running' AND attempts = :n\n                RETURNING id\n                "
            ),
            params,
        )
        if result.first() is None:
            logger.warning("automations.run_due.lease_lost id=%s org=%s", row_id, org_id)
        await db.commit()

    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        logger.warning("automations.run_due.no_tenant id=%s org=%s", row_id, org_id)
        await _settle("failed", "no tenant for org", history=True)
        return
    contact: Contact | None = None
    if contact_id:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id)
            )
        ).scalar_one_or_none()
    try:
        deferred = None
        deferred_node = None
        if action.get("type") == RESUME_MARKER:
            result = await resume_workflow(
                db,
                tenant=tenant,
                contact=contact,
                workflow_id=action.get("workflow_id", ""),
                resume_node=action.get("resume_node", ""),
                event=event,
                data=data,
            )
            logger.info(
                "automations.run_due.resumed id=%s org=%s wf=%s %s",
                row_id,
                org_id,
                action.get("workflow_id"),
                result,
            )
            if isinstance(result, dict):
                deferred = result.get("deferred")
                deferred_node = result.get("deferred_node")
        else:
            rec_decision = await apply_receipt_recovery(
                db, org_id=org_id, scheduled_action_id=row_id, current_attempt=attempts
            )
            if rec_decision == "ambiguous":
                await _settle("failed", "ambiguous_transport", history=True)
                return
            if rec_decision == "prior":
                await _settle("done", None)
                return
            token = None
            if await receipts_ready(db):
                maker = async_sessionmaker(AsyncEngine(db.get_bind()), expire_on_commit=False)
                token = bind_receipt_context(
                    scheduled_action_id=row_id, org_id=org_id, attempt=attempts, bind=maker
                )
            try:
                status = await execute_action(
                    db,
                    tenant=tenant,
                    contact=contact,
                    action=action,
                    event=event,
                    data=data,
                    rule_key=rule_key,
                )
            finally:
                reset_receipt_context(token)
            logger.info(
                "automations.run_due.executed id=%s org=%s type=%s status=%s",
                row_id,
                org_id,
                action.get("type"),
                status,
            )
            deferred = status
        if isinstance(deferred, str) and deferred.startswith("deferred:"):
            err = deferred.split(":", 1)[-1] or "deferred"
            params: dict = {
                "id": row_id,
                "org": org_id,
                "n": attempts,
                "ts": datetime.now(timezone.utc) + timedelta(hours=DEFERRED_ACTION_RETRY_HOURS),
                "err": err,
            }
            action_sql = ""
            if deferred_node and action.get("type") == RESUME_MARKER:
                stored = dict(action)
                stored["_event"] = event
                stored["_data"] = data
                stored["resume_node"] = deferred_node
                params["action"] = json.dumps(stored)
                action_sql = "action = CAST(:action AS jsonb),"
            result = await db.execute(
                text(
                    f"\n                    UPDATE crm.scheduled_actions\n                    SET status = 'pending',\n                        run_at = :ts,\n                        attempts = GREATEST(attempts - 1, 0),\n                        last_error = :err,\n                        claimed_at = NULL,\n                        leased_until = NULL,\n                        {action_sql}\n                        updated_at = NOW()\n                    WHERE id = :id AND org_id = :org AND status = 'running' AND attempts = :n\n                    RETURNING id\n                    "
                ),
                params,
            )
            if result.first() is None:
                logger.warning("automations.run_due.lease_lost id=%s org=%s", row_id, org_id)
            await db.commit()
            return
        await _settle("done", None)
    except Exception as exc:
        await db.rollback()
        if await has_unstamped_current(
            db, org_id=org_id, scheduled_action_id=row_id, attempt=attempts
        ):
            await _settle("failed", "ambiguous_transport", history=True)
        elif attempts < MAX_ATTEMPTS:
            await _settle(
                "pending",
                str(exc)[:500],
                retry_at=datetime.now(timezone.utc) + timedelta(seconds=RETRY_DELAY_SECONDS),
                history=True,
            )
        else:
            await _settle("failed", str(exc)[:500], history=True)
        logger.warning(
            "automations.run_due.failed id=%s attempts=%s err=%s", row_id, attempts, str(exc)[:200]
        )


async def _run_due() -> dict:
    factory = get_async_session_factory(system="automations")
    async with factory() as db:
        await _reap_expired(db)
        rows = await _claim_due(db)
        for row in rows:
            await _execute_one(db, row)
    if rows:
        logger.info("automations.run_due claimed=%s", len(rows))
    return {"claimed": len(rows)}


@celery_app.task(name="automations.run_due")
def run_due_task() -> dict:
    return asyncio.run(_run_due())


MESSAGE_SCAN_LOOKBACK = "30 minutes"
MESSAGE_SCAN_LIMIT = 200


async def _scan_inbound_messages() -> dict:
    factory = get_async_session_factory(system="automations")
    emitted = 0
    async with factory() as db:
        rows = (
            await db.execute(
                text(
                    "\n                    SELECT a.id AS activity_id, a.org_id, a.contact_id, a.body,\n                           a.meta\n                    FROM crm.activities a\n                    WHERE a.kind = 'sms'\n                      AND a.direction = 'inbound'\n                      AND a.created_at > NOW() - CAST(:lookback AS interval)\n                      AND COALESCE(a.meta->>'message_automation_seen', '') = ''\n                    ORDER BY a.created_at\n                    LIMIT :lim\n                    "
                ).bindparams(lookback=MESSAGE_SCAN_LOOKBACK),
                {"lim": MESSAGE_SCAN_LIMIT},
            )
        ).fetchall()
        for r in rows:
            await db.execute(
                text(
                    "\n                    UPDATE crm.activities\n                    SET meta = COALESCE(meta, '{}'::jsonb)\n                               || jsonb_build_object(\n                                    'message_automation_seen', NOW()::text)\n                    WHERE id = :id\n                    "
                ),
                {"id": r.activity_id},
            )
        await db.commit()
        from src.services.automations import emit_event
        from src.services.reply_alert import maybe_alert_inbound_reply

        tenants_by_org: dict = {}
        batch_org_ids = list({r.org_id for r in rows})
        if batch_org_ids:
            trows = (
                (await db.execute(select(Tenant).where(Tenant.org_id.in_(batch_org_ids))))
                .scalars()
                .all()
            )
            tenants_by_org = {t.org_id: t for t in trows}
        for r in rows:
            try:
                await emit_event(
                    db,
                    org_id=r.org_id,
                    event="message_received",
                    data={
                        "contact_id": str(r.contact_id) if r.contact_id else None,
                        "body": r.body or "",
                        "direction": "inbound",
                        "channel": "sms",
                        "from_number": (r.meta or {}).get("from_number"),
                        "activity_id": str(r.activity_id),
                    },
                )
                emitted += 1
            except Exception as exc:
                logger.warning(
                    "automations.scan_inbound.emit_failed id=%s %s", r.activity_id, str(exc)[:200]
                )
            try:
                await maybe_alert_inbound_reply(
                    db,
                    tenant=tenants_by_org.get(r.org_id),
                    activity_id=r.activity_id,
                    contact_id=r.contact_id,
                    body=r.body,
                    meta=r.meta,
                )
            except Exception as exc:
                logger.warning(
                    "automations.scan_inbound.reply_alert_failed id=%s %s",
                    r.activity_id,
                    str(exc)[:200],
                )
        await db.commit()
    if emitted:
        logger.info("automations.scan_inbound_messages emitted=%d", emitted)
    return {"emitted": emitted}


@celery_app.task(name="automations.scan_inbound_messages")
def scan_inbound_messages_task() -> dict:
    return asyncio.run(_scan_inbound_messages())
