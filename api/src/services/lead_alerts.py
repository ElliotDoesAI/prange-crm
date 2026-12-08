from __future__ import annotations
from src.core.config import settings as product_settings
import logging
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.models.crm import Contact
from src.core.models.organization import Organization
from src.services.email_accounts import fresh_access_token

logger = logging.getLogger(__name__)


def _recipients(org: Organization) -> list[str]:
    settings = org.settings or {} if isinstance(org.settings, dict) else {}
    notif = settings.get("notifications") or {}
    raw = notif.get("lead_alert_emails") or []
    if isinstance(raw, str):
        raw = [raw]
    return [e.strip() for e in raw if isinstance(e, str) and e.strip()]


def _contact_display(contact: Contact | None) -> str:
    if contact is None:
        return "a lead"
    name = " ".join((p for p in (contact.first_name, contact.last_name) if p)).strip()
    return name or contact.company or contact.email or "a lead"


async def _sender_account(db: AsyncSession, org: Organization):
    from src.services.email_accounts import canonical_org_account

    acct = await canonical_org_account(db, org.id, require_scope="gmail.send")
    if acct is not None:
        return acct
    if org.parent_org_id:
        return await canonical_org_account(db, org.parent_org_id, require_scope="gmail.send")
    return None


async def send_internal_email(
    db: AsyncSession, *, org: Organization, recipients: list[str], subject: str, body: str
) -> str:
    clean_recipients = [r.strip() for r in recipients or [] if isinstance(r, str) and r.strip()]
    if not clean_recipients:
        return "skipped"
    try:
        acct = await _sender_account(db, org)
        if acct is None:
            logger.warning("internal_email.no_sender org=%s", org.id)
            return "no_sender"
        from src.integrations import google_mail

        try:
            access_token = await fresh_access_token(db, acct)
        except Exception as exc:
            logger.warning("internal_email.token_failed org=%s %s", org.id, type(exc).__name__)
            return "failed"
        sent = 0
        for to in clean_recipients:
            result = await google_mail.send_email(
                from_email=acct.email,
                access_token=access_token,
                to=to,
                subject=subject,
                body_text=body,
                from_name=f"{product_settings.app_name}",
            )
            if result.get("status") == "sent":
                sent += 1
        logger.info(
            "internal_email.sent org=%s recipients=%d sent=%d", org.id, len(clean_recipients), sent
        )
        return "sent" if sent else "failed"
    except Exception:
        logger.warning("internal_email.unexpected org=%s", org.id)
        return "error"


async def send_lead_alert(
    db: AsyncSession, *, org_id, conversation_id, contact_id, preview: str, channel: str = "email"
) -> str:
    try:
        org_uuid = uuid.UUID(str(org_id))
        contact_uuid = uuid.UUID(str(contact_id)) if contact_id else None
        org = (
            await db.execute(select(Organization).where(Organization.id == org_uuid))
        ).scalar_one_or_none()
        if org is None:
            return "skipped"
        recipients = _recipients(org)
        if not recipients:
            return "skipped"
        contact = (
            (
                await db.execute(select(Contact).where(Contact.id == contact_uuid))
            ).scalar_one_or_none()
            if contact_uuid
            else None
        )
        display = _contact_display(contact)
        link = f"{app_settings.app_base_url.rstrip('/')}/dashboard/inbox?conversation={conversation_id}"
        ch = "reply" if channel == "email" else channel
        clean_preview = (preview or "").strip()
        if len(clean_preview) > 600:
            clean_preview = clean_preview[:600] + "…"
        subject = f"New {ch} from {display}"
        body = f"You've had a new {ch} from {display}.\n\n{clean_preview}\n\nRead it and reply here:\n{link}\n\n - {product_settings.app_name}"
        result = await send_internal_email(
            db, org=org, recipients=recipients, subject=subject, body=body
        )
        logger.info(
            "lead_alert.sent org=%s recipients=%d result=%s contact=%s",
            org_id,
            len(recipients),
            result,
            contact_id,
        )
        return result
    except Exception:
        logger.exception("lead_alert.unexpected org=%s", org_id)
        return "error"
