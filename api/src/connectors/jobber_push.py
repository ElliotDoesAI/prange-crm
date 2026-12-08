from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors.base import ConnectorError
from src.connectors.jobber import JobberConnector
from src.connectors.models import ConnectorAccount
from src.core.models.crm import Contact, Opportunity

logger = logging.getLogger(__name__)
PROVIDER = "jobber"


async def push_enabled(db: AsyncSession, org_id: uuid.UUID) -> bool:
    acct = (
        await db.execute(
            select(ConnectorAccount).where(
                ConnectorAccount.org_id == org_id, ConnectorAccount.provider == PROVIDER
            )
        )
    ).scalar_one_or_none()
    if acct is None or not acct.access_token:
        return False
    return bool((acct.meta or {}).get("push_enabled"))


QUALIFIED_CHANNELS = {"meta", "google", "referral"}
QUALIFIED_SOURCES = {"funnel", "webchat"}
DISQUALIFYING_TAGS = {
    "disqualified",
    "unqualified",
    "cold",
    "junk",
    "spam",
    "do-not-contact",
    "test-lead",
}
QUALIFYING_TAGS = {"qualified", "funnel_qualified", "hot", "interested"}


async def is_qualified_lead(
    db: AsyncSession, *, org_id: uuid.UUID, contact: Contact
) -> tuple[bool, str]:
    from src.services import suppression as suppression_app

    hits = await suppression_app.resolve_hits(
        db, org_id=org_id, phone=contact.phone, email=contact.email
    )
    if hits:
        return (False, "dnc")
    tags = {str(t).strip().lower() for t in contact.tags or []}
    if tags & DISQUALIFYING_TAGS:
        return (False, "disqualifying_tag")
    channel = (getattr(contact, "acquisition_channel", None) or "").strip().lower()
    source = (contact.source or "").strip().lower()
    if channel in QUALIFIED_CHANNELS:
        return (True, f"channel:{channel}")
    if source in QUALIFIED_SOURCES:
        return (True, f"source:{source}")
    if tags & QUALIFYING_TAGS:
        return (True, "tag:" + ",".join(sorted(tags & QUALIFYING_TAGS)))
    return (False, "not_inbound_or_tagged")


async def push_qualified_only(db: AsyncSession, org_id: uuid.UUID) -> bool:
    acct = (
        await db.execute(
            select(ConnectorAccount).where(
                ConnectorAccount.org_id == org_id, ConnectorAccount.provider == PROVIDER
            )
        )
    ).scalar_one_or_none()
    meta = (acct.meta if acct else None) or {}
    return bool(meta.get("push_qualified_only", True))


async def find_jobber_client(
    connector: JobberConnector, token: str, *, email: str | None, phone: str | None
) -> str | None:
    term = (email or phone or "").strip()
    if not term:
        return None
    try:
        data = await connector._gql(
            token,
            f'query {{\n              clients(first: 5, searchTerm: "{_escape(term)}") {{\n                nodes {{\n                  id\n                  emails {{ address }}\n                  phones {{ number }}\n                }}\n              }}\n            }}',
        )
    except ConnectorError as exc:
        logger.warning("jobber_push.search_failed %s", str(exc)[:200])
        return None
    want_email = (email or "").strip().lower() or None
    want_phone = _digits(phone)
    for node in (data.get("clients") or {}).get("nodes") or []:
        emails = {(e or {}).get("address", "").strip().lower() for e in node.get("emails") or []}
        phones = {_digits((p or {}).get("number")) for p in node.get("phones") or []}
        if want_email and want_email in emails or (want_phone and want_phone in phones):
            return node.get("id")
    return None


async def create_jobber_client(
    connector: JobberConnector, token: str, contact: Contact
) -> str | None:
    first = _gql_str(contact.first_name)
    last = _gql_str(contact.last_name)
    company = _gql_str(contact.company)
    email = _gql_str(contact.email)
    phone = _gql_str(contact.phone)
    emails_block = (
        f'emails: [{{ description: MAIN, primary: true, address: "{email}" }}]' if email else ""
    )
    phones_block = (
        f'phoneNumbers: [{{ description: MAIN, primary: true, number: "{phone}" }}]'
        if phone
        else ""
    )
    mutation = f'mutation {{\n      clientCreate(input: {{\n        firstName: "{first}"\n        lastName: "{last}"\n        companyName: "{company}"\n        {emails_block}\n        {phones_block}\n      }}) {{\n        client {{ id }}\n        userErrors {{ message }}\n      }}\n    }}'
    data = await connector._gql(token, mutation)
    payload = data.get("clientCreate") or {}
    errors = payload.get("userErrors") or []
    if errors:
        raise ConnectorError(f"jobber clientCreate userErrors: {errors}")
    client = payload.get("client") or {}
    return client.get("id")


async def push_lead(
    db: AsyncSession, *, org_id: uuid.UUID, contact_id: uuid.UUID
) -> dict[str, Any]:
    if not await push_enabled(db, org_id):
        return {"skipped": "push_disabled"}
    contact = (
        await db.execute(select(Contact).where(Contact.org_id == org_id, Contact.id == contact_id))
    ).scalar_one_or_none()
    if contact is None:
        return {"skipped": "contact_not_found"}
    existing_id = (contact.custom or {}).get("jobber_client_id")
    if existing_id:
        return {"skipped": "already_linked", "jobber_client_id": existing_id}
    if await push_qualified_only(db, org_id):
        qualified, reason = await is_qualified_lead(db, org_id=org_id, contact=contact)
        if not qualified:
            return {"skipped": "not_qualified", "reason": reason}
    connector = JobberConnector(org_id, db)
    try:
        token = await connector.refresh()
    except ConnectorError as exc:
        logger.warning("jobber_push.refresh_failed org=%s %s", org_id, str(exc)[:200])
        return {"error": "refresh_failed"}
    try:
        found = await find_jobber_client(connector, token, email=contact.email, phone=contact.phone)
    except ConnectorError as exc:
        logger.warning("jobber_push.search_error %s", str(exc)[:200])
        found = None
    jobber_id = found
    created = False
    if jobber_id is None:
        try:
            jobber_id = await create_jobber_client(connector, token, contact)
            created = bool(jobber_id)
        except ConnectorError as exc:
            logger.warning("jobber_push.create_failed org=%s %s", org_id, str(exc)[:200])
            return {"error": "create_failed", "detail": str(exc)[:200]}
    if jobber_id:
        custom = dict(contact.custom or {})
        custom["jobber_client_id"] = jobber_id
        contact.custom = custom
        await db.flush()
    return {"jobber_client_id": jobber_id, "created": created, "deduped": found is not None}


async def _resolve_jobber_job_id(
    db: AsyncSession, *, org_id: uuid.UUID, contact_id: uuid.UUID
) -> str | None:
    opp = (
        (
            await db.execute(
                select(Opportunity)
                .where(
                    Opportunity.org_id == org_id,
                    Opportunity.contact_id == contact_id,
                    Opportunity.external_source == PROVIDER,
                    Opportunity.external_id.isnot(None),
                )
                .order_by(Opportunity.created_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return opp.external_id if opp else None


async def push_booking_visit(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    contact_id: uuid.UUID,
    start_utc,
    end_utc,
    title: str,
    existing_visit_id: str | None = None,
) -> dict[str, Any]:
    if not await push_enabled(db, org_id):
        return {"skipped": "push_disabled"}
    connector = JobberConnector(org_id, db)
    try:
        token = await connector.refresh()
    except ConnectorError as exc:
        logger.warning("jobber_push.booking.refresh_failed org=%s %s", org_id, str(exc)[:200])
        return {"error": "refresh_failed"}
    if existing_visit_id:
        try:
            await connector.edit_visit_schedule(
                token, visit_id=existing_visit_id, start_utc=start_utc, end_utc=end_utc
            )
            return {"jobber_visit_id": existing_visit_id, "rescheduled": True}
        except ConnectorError as exc:
            logger.warning("jobber_push.booking.reschedule_failed %s", str(exc)[:200])
            return {"error": "reschedule_failed", "jobber_visit_id": existing_visit_id}
    job_id = await _resolve_jobber_job_id(db, org_id=org_id, contact_id=contact_id)
    if not job_id:
        return {"skipped": "no_jobber_job"}
    try:
        visit = await connector.create_visit(
            token, job_id=job_id, start_utc=start_utc, end_utc=end_utc, title=title
        )
    except ConnectorError as exc:
        logger.warning("jobber_push.booking.create_failed org=%s %s", org_id, str(exc)[:200])
        return {"error": "create_failed", "detail": str(exc)[:200]}
    return {"jobber_visit_id": visit.get("id"), "jobber_job_id": job_id, "created": True}


async def delete_booking_visit(
    db: AsyncSession, *, org_id: uuid.UUID, visit_id: str | None
) -> dict[str, Any]:
    if not visit_id:
        return {"skipped": "no_visit"}
    if not await push_enabled(db, org_id):
        return {"skipped": "push_disabled"}
    connector = JobberConnector(org_id, db)
    try:
        token = await connector.refresh()
        await connector.delete_visit(token, visit_id=visit_id)
        return {"deleted": True, "jobber_visit_id": visit_id}
    except ConnectorError as exc:
        logger.warning("jobber_push.booking.delete_failed %s", str(exc)[:200])
        return {"error": "delete_failed", "jobber_visit_id": visit_id}


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _gql_str(s: str | None) -> str:
    return _escape((s or "").strip())


def _digits(raw: str | None) -> str | None:
    if not raw:
        return None
    d = "".join((c for c in raw if c.isdigit()))
    return d[-10:] if len(d) >= 10 else d or None
