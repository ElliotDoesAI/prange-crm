from __future__ import annotations
import asyncio
import json
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
HEARTBEAT_EVERY_FRACTION = 3
HEARTBEAT_DEADLINE_FRACTION = 6
SYNC_LEASE_SECONDS = 7200
EVENT_LEASE_SECONDS = 300
SYNC_RUNS = "connector_sync_runs"
EVENTS = "connector_webhook_events"
_REAP_SQL = "\nUPDATE crm.connector_sync_runs\nSET outcome = 'expired',\n    finished_at = now(),\n    reason = 'lease_expired',\n    updated_at = now()\nWHERE finished_at IS NULL\n  AND lease_until < now()\n"
_CLAIM_SQL = "\nINSERT INTO crm.connector_sync_runs (\n    id, org_id, account_id, kind, lease_owner, lease_until, outcome, counters\n) VALUES (\n    :id, :org_id, :account_id, :kind, :owner,\n    now() + make_interval(secs => :ttl),\n    'running', '{}'::jsonb\n)\nON CONFLICT (org_id, account_id, kind) WHERE finished_at IS NULL DO NOTHING\nRETURNING id\n"
_SKIP_SQL = "\nINSERT INTO crm.connector_sync_runs (\n    id, org_id, account_id, kind, lease_owner, lease_until,\n    outcome, reason, finished_at, counters\n) VALUES (\n    :id, :org_id, :account_id, :kind, :owner, NULL,\n    'skipped', 'lease_held', now(), '{}'::jsonb\n)\nRETURNING id\n"
_RENEW_SQL = "\nUPDATE crm.connector_sync_runs\nSET lease_until = now() + make_interval(secs => :ttl)\nWHERE id = :id\n  AND org_id = :org_id\n  AND lease_owner = :owner\n  AND finished_at IS NULL\nRETURNING id, lease_until\n"
_SETTLE_SQL = "\nUPDATE crm.connector_sync_runs\nSET outcome = :outcome,\n    reason = :reason,\n    counters = CAST(:counters AS jsonb),\n    finished_at = now(),\n    updated_at = now()\nWHERE id = :id\n  AND org_id = :org_id\n  AND lease_owner = :owner\n  AND finished_at IS NULL\nRETURNING id\n"
_LEASE_UNTIL_SQL = (
    "\nSELECT lease_until\nFROM crm.connector_sync_runs\nWHERE id = :id\n  AND org_id = :org_id\n"
)
_EVENT_CLAIM_SQL = "\nUPDATE crm.connector_webhook_events\nSET lease_owner = :owner,\n    lease_until = now() + make_interval(secs => :ttl)\nWHERE id = :id\n  AND org_id = :org_id\n  AND (lease_until IS NULL OR lease_until < now())\nRETURNING id\n"
_EVENT_FINISH_SQL = "\nUPDATE crm.connector_webhook_events\nSET lease_owner = NULL,\n    lease_until = NULL\nWHERE id = :id\n  AND org_id = :org_id\n  AND lease_owner = :owner\nRETURNING id\n"


def _bare(table: str) -> str:
    name = table.split(".")[-1]
    if name not in {SYNC_RUNS, EVENTS}:
        raise ValueError(f"unsupported lease table: {table}")
    return name


def _as_uuid(key: Mapping[str, Any], name: str) -> uuid.UUID:
    value = key[name]
    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


def _ttl_seconds(ttl: float | int) -> int:
    return int(ttl)


@dataclass
class Claim:
    session: AsyncSession
    table: str
    id: uuid.UUID
    owner: str
    org_id: uuid.UUID | None = None

    async def finish(
        self, outcome: str, reason: str | None = None, counters: dict | None = None
    ) -> bool:
        return await finish(
            self.session,
            self.table,
            self.id,
            self.owner,
            outcome,
            reason,
            counters,
            org_id=self.org_id,
        )


async def reap_expired(session: AsyncSession, table: str) -> int:
    if _bare(table) != SYNC_RUNS:
        return 0
    result = await session.execute(text(_REAP_SQL))
    return int(result.rowcount or 0)


async def claim(
    session: AsyncSession, table: str, key: Mapping[str, Any], owner: str, ttl: float | int
) -> Claim | None:
    name = _bare(table)
    if name == SYNC_RUNS:
        return await _claim_sync_run(session, key, owner, ttl)
    return await _claim_event(session, key, owner, ttl)


async def _claim_sync_run(
    session: AsyncSession, key: Mapping[str, Any], owner: str, ttl: float | int
) -> Claim | None:
    org_id = _as_uuid(key, "org_id")
    account_id = _as_uuid(key, "account_id")
    kind = str(key["kind"])
    seconds = _ttl_seconds(ttl)
    await reap_expired(session, SYNC_RUNS)
    claimed = await session.execute(
        text(_CLAIM_SQL),
        {
            "id": uuid.uuid4(),
            "org_id": org_id,
            "account_id": account_id,
            "kind": kind,
            "owner": owner,
            "ttl": seconds,
        },
    )
    row_id = claimed.scalar_one_or_none()
    if row_id is not None:
        return Claim(session=session, table=SYNC_RUNS, id=row_id, owner=owner, org_id=org_id)
    await session.execute(
        text(_SKIP_SQL),
        {
            "id": uuid.uuid4(),
            "org_id": org_id,
            "account_id": account_id,
            "kind": kind,
            "owner": owner,
        },
    )
    return None


async def _claim_event(
    session: AsyncSession, key: Mapping[str, Any], owner: str, ttl: float | int
) -> Claim | None:
    row_id = _as_uuid(key, "id")
    org_id = _as_uuid(key, "org_id")
    result = await session.execute(
        text(_EVENT_CLAIM_SQL),
        {"id": row_id, "org_id": org_id, "owner": owner, "ttl": _ttl_seconds(ttl)},
    )
    held = result.scalar_one_or_none()
    if held is None:
        return None
    return Claim(session=session, table=EVENTS, id=row_id, owner=owner, org_id=org_id)


async def finish(
    session: AsyncSession,
    table: str,
    row_id: uuid.UUID,
    owner: str,
    outcome: str,
    reason: str | None = None,
    counters: dict | None = None,
    *,
    org_id: uuid.UUID | None = None,
) -> bool:
    name = _bare(table)
    if org_id is None:
        raise ValueError(f"{name} finish requires org_id")
    if name == EVENTS:
        result = await session.execute(
            text(_EVENT_FINISH_SQL), {"id": row_id, "org_id": org_id, "owner": owner}
        )
        return result.scalar_one_or_none() is not None
    result = await session.execute(
        text(_SETTLE_SQL),
        {
            "id": row_id,
            "org_id": org_id,
            "owner": owner,
            "outcome": outcome,
            "reason": reason,
            "counters": json.dumps(counters or {}),
        },
    )
    return result.scalar_one_or_none() is not None


def _as_counters(result: Any) -> dict:
    if result is None:
        return {}
    if isinstance(result, dict):
        return result
    as_dict = getattr(result, "as_dict", None)
    if callable(as_dict):
        out = as_dict()
        return out if isinstance(out, dict) else {}
    return {}


class _LeaseLostError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def _read_lease_until(session: AsyncSession, held: Claim) -> datetime:
    result = await session.execute(text(_LEASE_UNTIL_SQL), {"id": held.id, "org_id": held.org_id})
    value = result.scalar_one_or_none()
    if isinstance(value, datetime):
        return value
    return datetime.now(UTC)


async def _renew_once(session_factory: Any, held: Claim, seconds: int) -> datetime | None:
    async with session_factory() as session:
        result = await session.execute(
            text(_RENEW_SQL),
            {"id": held.id, "org_id": held.org_id, "owner": held.owner, "ttl": seconds},
        )
        row = result.one_or_none()
        await session.commit()
    if row is None:
        return None
    value = row.lease_until if hasattr(row, "lease_until") else row[1]
    return value if isinstance(value, datetime) else None


async def _run_body_with_heartbeat(
    session_factory: Any,
    session: AsyncSession,
    held: Claim,
    ttl: float | int,
    body: Any,
    last_confirmed_lease_until: datetime,
) -> Any:
    seconds = _ttl_seconds(ttl)
    interval = seconds / HEARTBEAT_EVERY_FRACTION
    slack = seconds / HEARTBEAT_DEADLINE_FRACTION
    confirmed = last_confirmed_lease_until
    body_task = asyncio.create_task(body(session))

    async def heartbeat() -> None:
        nonlocal confirmed
        while True:
            await asyncio.sleep(interval)
            now = datetime.now(UTC)
            until = confirmed
            if until.tzinfo is None:
                until = until.replace(tzinfo=UTC)
            timeout = (until - now).total_seconds() - slack
            if timeout <= 0:
                raise _LeaseLostError("deadline")
            try:
                renewed = await asyncio.wait_for(
                    _renew_once(session_factory, held, seconds), timeout=timeout
                )
            except TimeoutError as exc:
                raise _LeaseLostError("timeout") from exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                raise _LeaseLostError("exception") from exc
            if renewed is None:
                raise _LeaseLostError("no row")
            confirmed = renewed

    hb_task = asyncio.create_task(heartbeat())
    try:
        done, _pending = await asyncio.wait(
            {body_task, hb_task}, return_when=asyncio.FIRST_COMPLETED
        )
        hb_exc = None
        if hb_task in done and (not hb_task.cancelled()):
            hb_exc = hb_task.exception()
        if isinstance(hb_exc, _LeaseLostError):
            if not body_task.done():
                body_task.cancel()
                await asyncio.gather(body_task, return_exceptions=True)
            else:
                try:
                    body_task.result()
                except Exception:
                    pass
            raise hb_exc
        hb_task.cancel()
        await asyncio.gather(hb_task, return_exceptions=True)
        return await body_task
    except asyncio.CancelledError:
        body_task.cancel()
        hb_task.cancel()
        await asyncio.gather(body_task, hb_task, return_exceptions=True)
        raise


async def run_exclusive(
    session_factory: Any,
    table: str,
    key: Mapping[str, Any],
    owner: str,
    ttl: float | int,
    body: Any,
) -> str:
    held: Claim | None = None
    reason: str | None = None
    async with session_factory() as session:
        try:
            held = await claim(session, table, key, owner, ttl)
            if held is None:
                await session.commit()
                return "skipped"
            await session.commit()
            last_confirmed_lease_until = await _read_lease_until(session, held)
            if last_confirmed_lease_until.tzinfo is None:
                last_confirmed_lease_until = last_confirmed_lease_until.replace(tzinfo=UTC)
            if _bare(table) == SYNC_RUNS:
                result = await _run_body_with_heartbeat(
                    session_factory, session, held, ttl, body, last_confirmed_lease_until
                )
            else:
                result = await body(session)
            settled = await finish(
                session,
                table,
                held.id,
                held.owner,
                "ok",
                None,
                _as_counters(result),
                org_id=held.org_id,
            )
            if not settled:
                logger.warning(
                    "settle_missed id=%s org_id=%s owner=%s", held.id, held.org_id, held.owner
                )
            await session.commit()
            return "ok"
        except _LeaseLostError as lost:
            try:
                await session.rollback()
            except Exception:
                pass
            if held is not None:
                logger.warning(
                    "lease_lost id=%s org_id=%s owner=%s key=%s reason=%s",
                    held.id,
                    held.org_id,
                    held.owner,
                    dict(key),
                    lost.reason,
                )
            return "error"
        except Exception as exc:
            reason = str(exc)[:200]
    if held is not None:
        try:
            async with session_factory() as session:
                settled = await finish(
                    session, table, held.id, held.owner, "error", reason, {}, org_id=held.org_id
                )
                if not settled:
                    logger.warning(
                        "settle_missed id=%s org_id=%s owner=%s", held.id, held.org_id, held.owner
                    )
                await session.commit()
        except Exception:
            pass
    return "error"
