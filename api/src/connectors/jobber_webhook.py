from __future__ import annotations
import base64
import hashlib
import hmac
import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors.base import ConnectorError
from src.connectors.jobber import JobberConnector, _gql_lit, _norm_phone, _parse_ts, _to_float
from src.connectors.models import ConnectorAccount, ConnectorRevenue, ConnectorWebhookEvent
from src.core.config import settings

logger = logging.getLogger(__name__)
PROVIDER = "jobber"
ALLOW_SINGLE_ACCOUNT_FALLBACK = True
OCCURRED_AT_SENTINEL = datetime.fromisoformat("1970-01-01T00:00:00+00:00")
CONNECTOR_PAYLOAD_RETENTION_DAYS = 30
RESOLUTION_ACCOUNT_MATCH = "account_match"
RESOLUTION_AMBIGUOUS = "ambiguous"
RESOLUTION_FALLBACK = "single_account_fallback"
RESOLUTION_UNIDENTIFIED = "unidentified_ambiguous"
RESOLUTION_UNMATCHED = "unmatched"
REFUSAL_MODES = frozenset({RESOLUTION_AMBIGUOUS, RESOLUTION_UNIDENTIFIED, RESOLUTION_UNMATCHED})
EVENT_LEASE_SECONDS = 300
EVENT_RETRY_BACKOFF_SECONDS = (60, 300, 1800, 7200, 28800, 86400)
MAX_EVENT_ATTEMPTS = 7


def backoff_for(attempts: int) -> int:
    if attempts < 1:
        return EVENT_RETRY_BACKOFF_SECONDS[0]
    index = min(attempts, len(EVENT_RETRY_BACKOFF_SECONDS)) - 1
    return EVENT_RETRY_BACKOFF_SECONDS[index]


class EventBusy(ConnectorError):
    pass


class EventNotDue(ConnectorError):
    pass


HANDLED_TOPICS: frozenset[str] = frozenset(
    {
        "CLIENT_CREATE",
        "CLIENT_UPDATE",
        "REQUEST_CREATE",
        "REQUEST_UPDATE",
        "QUOTE_CREATE",
        "QUOTE_UPDATE",
        "JOB_CREATE",
        "JOB_UPDATE",
        "INVOICE_CREATE",
        "INVOICE_UPDATE",
        "PAYMENT_CREATE",
        "PAYMENT_UPDATE",
    }
)


def _signing_secret() -> str:
    return (settings.jobber_webhook_secret or "").strip()


def verify_signature(raw_body: bytes, signature: str | None) -> bool:
    secret = _signing_secret()
    if not secret or not signature:
        return False
    mac = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256)
    b64 = base64.b64encode(mac.digest()).decode("ascii")
    hexd = mac.hexdigest()
    provided = signature.strip()
    return hmac.compare_digest(provided, b64) or hmac.compare_digest(provided.lower(), hexd)


class JobberWebhookEvent:
    __slots__ = ("topic", "item_id", "account_id", "occurred_at", "raw")

    def __init__(
        self,
        *,
        topic: str,
        item_id: str,
        account_id: str | None,
        occurred_at: datetime | None,
        raw: dict[str, Any],
    ) -> None:
        self.topic = topic
        self.item_id = item_id
        self.account_id = account_id
        self.occurred_at = occurred_at
        self.raw = raw


def parse_event(body: dict[str, Any]) -> JobberWebhookEvent | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    evt = (data or {}).get("webHookEvent") or body.get("webHookEvent") or data or {}
    if not isinstance(evt, dict):
        return None
    topic = (evt.get("topic") or body.get("topic") or "").strip().upper()
    item_id = str(
        evt.get("itemId") or evt.get("item_id") or evt.get("id") or body.get("itemId") or ""
    ).strip()
    if not topic or not item_id:
        return None
    account_id = evt.get("accountId") or evt.get("account_id") or body.get("accountId") or None
    occurred_at = _parse_ts(
        evt.get("occurredAt") or evt.get("occurred_at") or body.get("occurredAt")
    )
    return JobberWebhookEvent(
        topic=topic,
        item_id=item_id,
        account_id=str(account_id) if account_id else None,
        occurred_at=occurred_at,
        raw=body,
    )


@dataclass(frozen=True)
class Resolution:
    mode: str
    org_id: uuid.UUID | None = None
    account: ConnectorAccount | None = None
    candidates: tuple[ConnectorAccount, ...] = field(default_factory=tuple)


def canonical_json(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def payload_sha256(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def _verification_pass() -> dict[str, str]:
    return {
        "scheme": "hmac-sha256-b64",
        "header": "X-Jobber-Hmac-SHA256",
        "result": "pass",
        "checked_at": now_utc().isoformat(),
    }


async def _provider_accounts(
    db: AsyncSession, *, external_account_id: str | None, limit: int | None
) -> list[ConnectorAccount]:
    stmt = select(ConnectorAccount).where(ConnectorAccount.provider == PROVIDER)
    if external_account_id is not None:
        stmt = stmt.where(ConnectorAccount.external_account_id == external_account_id)
    if limit is not None:
        stmt = stmt.limit(limit)
    return list((await db.execute(stmt)).scalars().all())


async def resolve_account(db: AsyncSession, event: JobberWebhookEvent) -> Resolution:
    if event.account_id:
        matched = list(
            (
                await db.execute(
                    select(ConnectorAccount)
                    .where(
                        ConnectorAccount.provider == PROVIDER,
                        ConnectorAccount.external_account_id == event.account_id,
                    )
                    .limit(2)
                )
            )
            .scalars()
            .all()
        )
        if len(matched) == 1:
            acct = matched[0]
            return Resolution(
                mode=RESOLUTION_ACCOUNT_MATCH, org_id=acct.org_id, account=acct, candidates=(acct,)
            )
        if len(matched) >= 2:
            all_matched = await _provider_accounts(
                db, external_account_id=event.account_id, limit=None
            )
            return Resolution(mode=RESOLUTION_AMBIGUOUS, candidates=tuple(all_matched))
    everyone = await _provider_accounts(db, external_account_id=None, limit=2)
    if ALLOW_SINGLE_ACCOUNT_FALLBACK and len(everyone) == 1:
        acct = everyone[0]
        return Resolution(
            mode=RESOLUTION_FALLBACK, org_id=acct.org_id, account=acct, candidates=(acct,)
        )
    if event.account_id is None and len(everyone) >= 2:
        all_accts = await _provider_accounts(db, external_account_id=None, limit=None)
        return Resolution(mode=RESOLUTION_UNIDENTIFIED, candidates=tuple(all_accts))
    all_accts = (
        await _provider_accounts(db, external_account_id=None, limit=None)
        if len(everyone) >= 2
        else everyone
    )
    return Resolution(mode=RESOLUTION_UNMATCHED, candidates=tuple(all_accts))


async def resolve_org_id(db: AsyncSession, event: JobberWebhookEvent) -> uuid.UUID | None:
    return (await resolve_account(db, event)).org_id


async def _write_refusal_activities(
    db: AsyncSession, *, event: JobberWebhookEvent, resolved: Resolution
) -> None:
    from src.services.timeline import record

    seen: set[uuid.UUID] = set()
    for cand in resolved.candidates:
        if cand.org_id in seen:
            continue
        seen.add(cand.org_id)
        await record(
            db,
            org_id=cand.org_id,
            contact_id=None,
            kind="connector_webhook_refused",
            body=f"Jobber webhook refused: {resolved.mode}",
            actor="system",
            meta={
                "provider": PROVIDER,
                "topic": event.topic,
                "item_id": event.item_id,
                "provider_account_id": event.account_id or "",
                "resolution": resolved.mode,
            },
        )


async def _reselect_event(
    db: AsyncSession,
    *,
    org_id: uuid.UUID | None,
    provider_account_id: str,
    topic: str,
    item_id: str,
    occurred_at: datetime,
) -> ConnectorWebhookEvent | None:
    stmt = select(ConnectorWebhookEvent).where(
        ConnectorWebhookEvent.provider == PROVIDER,
        ConnectorWebhookEvent.topic == topic,
        ConnectorWebhookEvent.item_id == item_id,
        ConnectorWebhookEvent.occurred_at == occurred_at,
        ConnectorWebhookEvent.provider_account_id == provider_account_id,
    )
    if org_id is None:
        stmt = stmt.where(ConnectorWebhookEvent.org_id.is_(None))
    else:
        stmt = stmt.where(ConnectorWebhookEvent.org_id == org_id)
    return (await db.execute(stmt)).scalars().first()


async def record_event(
    db: AsyncSession,
    *,
    org_id: uuid.UUID | None,
    event: JobberWebhookEvent,
    resolution: Resolution | None = None,
    verification: dict[str, Any] | None = None,
    account: ConnectorAccount | None = None,
) -> tuple[ConnectorWebhookEvent, bool]:
    resolved = resolution if resolution is not None else await resolve_account(db, event)
    row_org_id = resolved.org_id if resolved.org_id is not None else org_id
    acct = account if account is not None else resolved.account
    provider_account_id = event.account_id or ""
    if event.occurred_at is None:
        occurred_at = OCCURRED_AT_SENTINEL
        sentineled = True
    else:
        occurred_at = event.occurred_at
        sentineled = False
    evidence = verification if verification is not None else _verification_pass()
    digest = payload_sha256(event.raw)
    retention_until = now_utc() + timedelta(days=CONNECTOR_PAYLOAD_RETENTION_DAYS)
    new_id = uuid.uuid4()
    table = ConnectorWebhookEvent.__table__
    values = {
        "id": new_id,
        "org_id": row_org_id,
        "provider": PROVIDER,
        "topic": event.topic,
        "item_id": event.item_id,
        "occurred_at": occurred_at,
        "status": "pending",
        "payload": event.raw,
        "account_id": acct.id if acct is not None else None,
        "provider_account_id": provider_account_id,
        "payload_sha256": digest,
        "verification": evidence,
        "resolution": resolved.mode,
        "retention_until": retention_until,
        "occurred_at_sentineled": sentineled,
    }
    if row_org_id is not None:
        conflict = (
            pg_insert(table)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[
                    "org_id",
                    "provider",
                    "provider_account_id",
                    "topic",
                    "item_id",
                    "occurred_at",
                ],
                index_where=table.c.org_id.is_not(None),
            )
            .returning(table.c.id)
        )
    else:
        conflict = (
            pg_insert(table)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[
                    "provider",
                    "provider_account_id",
                    "topic",
                    "item_id",
                    "occurred_at",
                ],
                index_where=table.c.org_id.is_(None),
            )
            .returning(table.c.id)
        )
    async with db.begin_nested():
        inserted_id = (await db.execute(conflict)).scalar_one_or_none()
    if inserted_id is None:
        existing = await _reselect_event(
            db,
            org_id=row_org_id,
            provider_account_id=provider_account_id,
            topic=event.topic,
            item_id=event.item_id,
            occurred_at=occurred_at,
        )
        if existing is None:
            raise RuntimeError("connector webhook on_conflict returned no row")
        return (existing, False)
    row = await db.get(ConnectorWebhookEvent, inserted_id)
    if row is None:
        raise RuntimeError("connector webhook insert missing on reload")
    if resolved.mode in REFUSAL_MODES:
        await _write_refusal_activities(db, event=event, resolved=resolved)
    return (row, True)


_CLIENT_FIELDS = (
    "\n  id firstName lastName companyName\n  emails {{ address }}\n  phones {{ number }}\n"
)


async def apply_event(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    event: JobberWebhookEvent,
    ledger: ConnectorWebhookEvent | None = None,
    scheduled: bool = False,
    claim_out: dict[str, Any] | None = None,
) -> dict[str, Any]:
    claim = await _enter_apply(db, org_id=org_id, event=event, ledger=ledger, scheduled=scheduled)
    if claim is None:
        raise EventBusy("busy")
    if claim_out is not None:
        claim_out.update(claim)
    success = False
    try:
        result = await _apply_event_body(db, org_id=org_id, event=event)
        success = True
        return result
    finally:
        await _leave_apply(db, claim, success=success)


async def _enter_apply(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    event: JobberWebhookEvent,
    ledger: ConnectorWebhookEvent | None,
    scheduled: bool = False,
) -> dict[str, Any] | None:
    row = ledger
    if row is not None and row.org_id != org_id:
        return None
    if row is None:
        stmt = select(ConnectorWebhookEvent).where(
            ConnectorWebhookEvent.org_id == org_id,
            ConnectorWebhookEvent.provider == PROVIDER,
            ConnectorWebhookEvent.topic == event.topic,
            ConnectorWebhookEvent.item_id == event.item_id,
        )
        if event.occurred_at is not None:
            stmt = stmt.where(ConnectorWebhookEvent.occurred_at == event.occurred_at)
        row = (await db.execute(stmt)).scalars().first()
    if row is None:
        if scheduled:
            raise EventNotDue("not_due")
        return {"id": None, "owner": None, "org_id": org_id}
    owner = str(uuid.uuid4())
    if scheduled:
        lock_sql = "SELECT id FROM crm.connector_webhook_events WHERE id = :id AND org_id = :org_id   AND (lease_until IS NULL OR lease_until < now())   AND status = 'error'   AND next_attempt_at <= now()   AND attempts < 7 FOR UPDATE SKIP LOCKED"
    else:
        lock_sql = "SELECT id FROM crm.connector_webhook_events WHERE id = :id AND org_id = :org_id   AND (lease_until IS NULL OR lease_until < now()) FOR UPDATE SKIP LOCKED"
    locked = (await db.execute(text(lock_sql), {"id": str(row.id), "org_id": str(org_id)})).first()
    if locked is None:
        if scheduled:
            due = (
                await db.execute(
                    text(
                        "SELECT (status = 'error'    AND next_attempt_at IS NOT NULL    AND next_attempt_at <= now()    AND attempts < 7) AS due FROM crm.connector_webhook_events WHERE id = :id AND org_id = :org_id"
                    ),
                    {"id": str(row.id), "org_id": str(org_id)},
                )
            ).first()
            if due is None or not due[0]:
                raise EventNotDue("not_due")
        return None
    claimed = (
        await db.execute(
            text(
                "UPDATE crm.connector_webhook_events SET lease_owner = :owner,     lease_until = now() + (:ttl * interval '1 second'),     attempts = attempts + 1 WHERE id = :id AND org_id = :org_id RETURNING id, attempts"
            ),
            {"owner": owner, "ttl": EVENT_LEASE_SECONDS, "id": str(row.id), "org_id": str(org_id)},
        )
    ).first()
    await db.flush()
    if claimed is None:
        return None
    return {"id": row.id, "owner": owner, "org_id": org_id, "attempts": claimed[1]}


async def _leave_apply(db: AsyncSession, claim: dict[str, Any], *, success: bool = False) -> None:
    if not claim or not claim.get("id") or (not claim.get("owner")):
        return
    attempts = int(claim.get("attempts") or 0)
    if success or attempts >= MAX_EVENT_ATTEMPTS:
        next_at: datetime | None = None
    else:
        next_at = now_utc() + timedelta(seconds=backoff_for(attempts))
    await db.execute(
        text(
            "UPDATE crm.connector_webhook_events SET lease_owner = NULL, lease_until = NULL,     next_attempt_at = :next_attempt_at WHERE id = :id AND org_id = :org_id AND lease_owner = :owner"
        ),
        {
            "id": str(claim["id"]),
            "org_id": str(claim["org_id"]),
            "owner": claim["owner"],
            "next_attempt_at": next_at,
        },
    )
    await db.flush()


async def _apply_event_body(
    db: AsyncSession, *, org_id: uuid.UUID, event: JobberWebhookEvent
) -> dict[str, Any]:
    connector = JobberConnector(org_id, db)
    token = await connector.refresh()
    family = event.topic.split("_", 1)[0]
    if family == "CLIENT":
        return await _apply_client(db, connector, token, event)
    if family == "REQUEST":
        return await _apply_request(db, connector, token, event)
    if family == "QUOTE":
        return await _apply_quote(db, connector, token, event)
    if family == "JOB":
        return await _apply_job(db, connector, token, event)
    if family == "INVOICE":
        return await _apply_invoice(db, connector, token, event)
    if family == "PAYMENT":
        return await _apply_payment(db, connector, token, event)
    return {"skipped": "unhandled_topic", "topic": event.topic}


def _client_block(node: dict[str, Any]) -> dict[str, Any]:
    emails = node.get("emails") or []
    phones = node.get("phones") or []
    return {
        "first": node.get("firstName"),
        "last": node.get("lastName"),
        "email": (emails[0] or {}).get("address") if emails else None,
        "phone": (phones[0] or {}).get("number") if phones else None,
        "company": node.get("companyName"),
    }


async def _apply_client(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    data = await connector._gql(
        token, f'query {{ client(id: "{_gql_lit(event.item_id)}") {{ {_CLIENT_FIELDS} }} }}'
    )
    node = data.get("client")
    if not node:
        return {"skipped": "client_not_found", "item_id": event.item_id}
    contact = await connector.upsert_contact_from_block(_client_block(node))
    return {"contact_id": str(contact.id) if contact else None, "topic": event.topic}


async def _apply_request(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    from src.services.automations import emit_event
    from src.services.timeline import record

    data = await connector._gql(
        token,
        f'query {{\n          request(id: "{_gql_lit(event.item_id)}") {{\n            id title createdAt\n            client {{ {_CLIENT_FIELDS} }}\n          }}\n        }}',
    )
    node = data.get("request")
    if not node:
        return {"skipped": "request_not_found", "item_id": event.item_id}
    client = node.get("client") or {}
    contact = await connector.upsert_contact_from_block(_client_block(client))
    if contact is None:
        return {"skipped": "no_contact"}
    from src.core.models.activity import Activity

    dupe = (
        await db.execute(
            select(Activity.id).where(
                Activity.org_id == connector.org_id,
                Activity.kind == "lead_created",
                Activity.meta["jobber_request_id"].astext == event.item_id,
            )
        )
    ).scalar_one_or_none()
    if dupe:
        return {"deduped": True, "contact_id": str(contact.id)}
    await record(
        db,
        org_id=connector.org_id,
        contact_id=contact.id,
        kind="lead_created",
        body=f"Jobber request: {node.get('title') or 'New request'}",
        actor="system",
        meta={
            "connector": "jobber",
            "source": "jobber_request",
            "jobber_request_id": event.item_id,
            "created_at": node.get("createdAt"),
        },
    )
    await emit_event(
        db,
        org_id=connector.org_id,
        event="lead_created",
        data={
            "contact_id": str(contact.id),
            "first_name": contact.first_name,
            "last_name": contact.last_name,
            "phone": contact.phone,
            "email": contact.email,
            "source": "jobber_request",
        },
    )
    return {"contact_id": str(contact.id), "lead_created": True}


async def _apply_quote(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    data = await connector._gql(
        token,
        f'query {{\n          quote(id: "{_gql_lit(event.item_id)}") {{\n            id quoteNumber quoteStatus amounts {{ total }} createdAt\n            client {{ {_CLIENT_FIELDS} }}\n          }}\n        }}',
    )
    node = data.get("quote")
    if not node:
        return {"skipped": "quote_not_found", "item_id": event.item_id}
    client = node.get("client") or {}
    contact = await connector.upsert_contact_from_block(_client_block(client))
    if contact is None:
        return {"skipped": "no_contact"}
    amounts = node.get("amounts") or {}
    total = _to_float(amounts.get("total"))
    q_no = node.get("quoteNumber")
    title = f"Jobber Quote #{q_no}" if q_no else "Jobber Quote"
    status = _opp_status_from_quote(node.get("quoteStatus"))
    opp = await connector.upsert_opportunity(
        contact_id=contact.id, external_id=event.item_id, title=title, value=total, status=status
    )
    return {"opportunity_id": str(opp.id) if opp else None, "topic": event.topic}


async def _apply_job(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    from src.services.timeline import record

    data = await connector._gql(
        token,
        f'query {{\n          job(id: "{_gql_lit(event.item_id)}") {{\n            id jobNumber title jobStatus total createdAt\n            client {{ {_CLIENT_FIELDS} }}\n          }}\n        }}',
    )
    node = data.get("job")
    if not node:
        return {"skipped": "job_not_found", "item_id": event.item_id}
    client = node.get("client") or {}
    contact = await connector.upsert_contact_from_block(_client_block(client))
    if contact is None:
        return {"skipped": "no_contact"}
    total = _to_float(node.get("total"))
    job_no = node.get("jobNumber")
    title = node.get("title") or (f"Jobber Job #{job_no}" if job_no else "Jobber Job")
    opp = await connector.upsert_opportunity(
        contact_id=contact.id, external_id=event.item_id, title=title, value=total, status="open"
    )
    await record(
        db,
        org_id=connector.org_id,
        contact_id=contact.id,
        kind="note",
        body=f"Jobber job updated: {title}",
        actor="system",
        meta={
            "connector": "jobber",
            "jobber_job_id": event.item_id,
            "job_number": job_no,
            "status": (node.get("jobStatus") or "").lower(),
            "amount": total,
        },
    )
    return {"opportunity_id": str(opp.id) if opp else None, "topic": event.topic}


async def _apply_invoice(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    data = await connector._gql(
        token,
        f'query {{\n          invoice(id: "{_gql_lit(event.item_id)}") {{\n            id invoiceNumber invoiceStatus amounts {{ total }} createdAt\n            client {{ {_CLIENT_FIELDS} }}\n          }}\n        }}',
    )
    node = data.get("invoice")
    if not node:
        return {"skipped": "invoice_not_found", "item_id": event.item_id}
    if (node.get("invoiceStatus") or "").lower() != "paid":
        return {"skipped": "invoice_not_paid", "status": node.get("invoiceStatus")}
    client = node.get("client") or {}
    contact = await connector.upsert_contact_from_block(_client_block(client))
    amounts = node.get("amounts") or {}
    amount = _to_float(amounts.get("total"))
    row = await upsert_revenue(
        db,
        org_id=connector.org_id,
        external_id=event.item_id,
        kind="invoice",
        contact_id=contact.id if contact else None,
        amount=amount,
        occurred_at=_parse_ts(node.get("createdAt")) or event.occurred_at,
        meta={"invoice_number": node.get("invoiceNumber"), "status": "paid"},
        origin=revenue_origin(contact),
    )
    return {"revenue_id": str(row.id), "amount": amount, "topic": event.topic}


async def _apply_payment(
    db: AsyncSession, connector: JobberConnector, token: str, event: JobberWebhookEvent
) -> dict[str, Any]:
    data = await connector._gql(
        token,
        f'query {{\n          paymentRecord(id: "{_gql_lit(event.item_id)}") {{\n            id amount paymentType entryDate\n            client {{ {_CLIENT_FIELDS} }}\n          }}\n        }}',
    )
    node = data.get("paymentRecord")
    if not node:
        return {"skipped": "payment_not_found", "item_id": event.item_id}
    client = node.get("client") or {}
    contact = await connector.upsert_contact_from_block(_client_block(client))
    amount = _to_float(node.get("amount"))
    row = await upsert_revenue(
        db,
        org_id=connector.org_id,
        external_id=event.item_id,
        kind="payment",
        contact_id=contact.id if contact else None,
        amount=amount,
        occurred_at=_parse_ts(node.get("entryDate")) or event.occurred_at,
        meta={"payment_type": node.get("paymentType")},
        origin=revenue_origin(contact),
    )
    return {"revenue_id": str(row.id), "amount": amount, "topic": event.topic}


def _opp_status_from_quote(quote_status: str | None) -> str:
    s = (quote_status or "").lower()
    if s in ("approved", "converted"):
        return "won"
    if s in ("archived",):
        return "lost"
    return "open"


def revenue_origin(contact: Any) -> dict[str, Any] | None:
    if contact is None:
        return None
    attr = getattr(contact, "attribution", None) or {}
    origin = {
        "contact_id": str(getattr(contact, "id", "") or "") or None,
        "channel": getattr(contact, "acquisition_channel", None),
        "source": getattr(contact, "source", None),
        "ad_id": attr.get("ad_id"),
        "fbclid": attr.get("fbclid"),
        "gclid": attr.get("gclid"),
        "utm_source": attr.get("utm_source"),
        "utm_campaign": attr.get("utm_campaign"),
    }
    cleaned = {k: v for k, v in origin.items() if v}
    return cleaned or None


async def upsert_revenue(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    external_id: str,
    kind: str,
    contact_id: uuid.UUID | None,
    amount: float,
    occurred_at: datetime | None,
    meta: dict[str, Any] | None = None,
    origin: dict[str, Any] | None = None,
    source: str = PROVIDER,
) -> ConnectorRevenue:
    amount_cents = int(round(amount * 100))
    ins_meta = dict(meta or {})
    if origin:
        ins_meta["origin"] = origin
    row = (
        (
            await db.execute(
                select(ConnectorRevenue).where(
                    ConnectorRevenue.org_id == org_id,
                    ConnectorRevenue.source == source,
                    ConnectorRevenue.kind == kind,
                    ConnectorRevenue.external_id == external_id,
                )
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        row = ConnectorRevenue(
            org_id=org_id,
            source=source,
            external_id=external_id,
            kind=kind,
            contact_id=contact_id,
            amount_cents=amount_cents,
            currency="usd",
            occurred_at=occurred_at,
            meta=ins_meta or None,
        )
        db.add(row)
        await db.flush()
    else:
        row.amount_cents = amount_cents
        if contact_id is not None:
            row.contact_id = contact_id
        if occurred_at is not None:
            row.occurred_at = occurred_at
        if meta is not None or origin:
            merged = dict(row.meta or {})
            if meta:
                merged.update(meta)
            if origin:
                merged["origin"] = origin
            row.meta = merged
    await db.flush()
    return row


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
