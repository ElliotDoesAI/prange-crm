from __future__ import annotations
import logging
import uuid
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Tenant

logger = logging.getLogger(__name__)
_BODY_EXCERPT_MAX = 140


def _opted_in(tenant: Tenant | None) -> dict | None:
    if tenant is None:
        return None
    alert = (getattr(tenant, "agent_config", None) or {}).get("lead_alert") or {}
    if (
        alert.get("enabled")
        and alert.get("notify_on_reply")
        and alert.get("numbers")
        and alert.get("from_number")
    ):
        return alert
    return None


def _build_message(alert: dict, contact: Contact, body: str | None) -> str:
    biz = alert.get("business_name") or "your business"
    name = (
        " ".join((p for p in [contact.first_name, contact.last_name] if p)).strip()
        or contact.company
        or "A lead"
    )
    excerpt = " ".join((body or "").split())
    if len(excerpt) > _BODY_EXCERPT_MAX:
        excerpt = excerpt[: _BODY_EXCERPT_MAX - 1].rstrip() + "…"
    return f'''💬 New reply for {biz}!\n\n{name}: "{excerpt}"\n\nPhone: {contact.phone or " - "}\n\nReply fast - it's in your CRM.'''


async def maybe_alert_inbound_reply(
    db: AsyncSession,
    *,
    tenant: Tenant | None,
    activity_id: uuid.UUID | str,
    contact_id: uuid.UUID | str | None,
    body: str | None,
    meta: dict | None,
) -> dict:
    if contact_id is None:
        return {"sent": 0, "attempted": 0, "skipped": "no_contact"}
    if (meta or {}).get("reply_alert_sent"):
        return {"sent": 0, "attempted": 0, "skipped": "already_sent"}
    alert = _opted_in(tenant)
    if alert is None or tenant is None:
        return {"sent": 0, "attempted": 0, "skipped": "not_opted_in"}
    contact = (
        await db.execute(
            select(Contact).where(Contact.org_id == tenant.org_id, Contact.id == contact_id)
        )
    ).scalar_one_or_none()
    if contact is None:
        return {"sent": 0, "attempted": 0, "skipped": "contact_missing"}
    from src.integrations.telephony import send_sms as _alert_send_sms

    msg = _build_message(alert, contact, body)
    numbers = [str(n) for n in alert["numbers"] if n]
    sent = 0
    for num in numbers:
        try:
            res = await _alert_send_sms(
                db=db,
                location_id=tenant.location_id,
                to=num,
                body=msg,
                from_number=alert["from_number"],
            )
            if (res or {}).get("status") == "sent":
                sent += 1
        except Exception:
            logger.warning('reply_alert.sms_failed org=%s', tenant.org_id)
    await db.execute(
        text(
            "UPDATE crm.activities SET meta = COALESCE(meta, '{}'::jsonb)     || jsonb_build_object('reply_alert_sent', NOW()::text) WHERE id = CAST(:id AS uuid)"
        ),
        {"id": str(activity_id)},
    )
    logger.info(
        "reply_alert.sent org=%s contact=%s recipients=%d sent=%d",
        tenant.org_id,
        contact.id,
        len(numbers),
        sent,
    )
    return {"sent": sent, "attempted": len(numbers), "skipped": None}
