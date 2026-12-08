from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.crm import Contact, Opportunity

logger = logging.getLogger(__name__)
WON_STATUS = "won"
_NOTIFIER_USERNAME = "crm-notifier"
_CARD_COLOR = "#1f8b4c"


async def is_closed_won_client(
    db: AsyncSession, *, org_id: uuid.UUID | str, contact_id: uuid.UUID | str | None
) -> bool:
    if not contact_id:
        return False
    row = (
        await db.execute(
            select(Opportunity.id)
            .where(
                Opportunity.org_id == org_id,
                Opportunity.contact_id == contact_id,
                Opportunity.status == WON_STATUS,
            )
            .limit(1)
        )
    ).first()
    return row is not None


def _one_line(text_: str | None) -> str:
    return (text_ or "").replace("\r", " ").replace("\n", " ").strip()


def _contact_link(contact_id: uuid.UUID | str | None) -> str:
    base = (settings.app_base_url or "").strip().rstrip("/")
    if not contact_id or not base:
        return ""
    return f"\n\n[View in CRM]({base}/dashboard/contacts/{contact_id})"


async def _post_card(*, channel: str, attachment: dict[str, Any]) -> None:
    try:
        from src.services.team_chat_notify import notify_team

        await notify_team(
            channel=channel,
            text=attachment.get("fallback") or attachment.get("title"),
            attachments=[attachment],
            username=_NOTIFIER_USERNAME,
        )
    except Exception as exc:
        logger.warning("client_alerts.post_failed %s", str(exc)[:200])


async def notify_client_reply(
    db: AsyncSession,
    *,
    org_id: uuid.UUID | str | None,
    contact_id: uuid.UUID | str | None,
    channel: str,
    body: str,
) -> bool:
    try:
        if not org_id or not contact_id:
            return False
        if not await is_closed_won_client(db, org_id=org_id, contact_id=contact_id):
            return False
        contact = (
            await db.execute(select(Contact).where(Contact.id == contact_id))
        ).scalar_one_or_none()
        if contact is None:
            return False
        name = contact.full_name or contact.company or "Client"
        dest = "notifications"
        attachment = {
            "fallback": f"Client reply from {name}",
            "color": _CARD_COLOR,
            "title": f"💬 Client Reply - {name}",
            "text": f"**Their Message:**\n{_one_line(body)}{_contact_link(contact.id)}",
            "fields": [
                {"short": True, "title": "Client", "value": name},
                {"short": True, "title": "Channel", "value": channel},
                {"short": True, "title": "Company", "value": contact.company or "-"},
                {"short": True, "title": "Contact", "value": contact.email or contact.phone or "-"},
            ],
        }
        await _post_card(channel=dest, attachment=attachment)
        logger.info(
            "client_alerts.posted org=%s contact=%s channel=%s", org_id, contact_id, channel
        )
        return True
    except Exception:
        logger.exception("client_alerts.notify_failed org=%s contact=%s", org_id, contact_id)
        return False
