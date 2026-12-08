from __future__ import annotations
from src.core.models.suppression import ConsentRecord
import logging
import secrets
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Conversation, Tenant
from src.core.models.organization import Organization
from src.services.acquisition_channel import derive_channel
from src.services.automations import emit_event
from src.services.timeline import record

logger = logging.getLogger(__name__)
_URL_ATTRIBUTION_KEYS = (
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "campaignid",
    "adgroupid",
    "matchtype",
)
_CUSTOM_ATTR_MAP = {
    "gclid": ("gclid",),
    "fbclid": ("fbclid",),
    "utm_source": ("utm_source",),
    "utm_medium": ("utm_medium",),
    "utm_campaign": ("utm_campaign",),
    "keyword": ("utm_term", "keyword"),
    "ad": ("utm_content", "ad_id", "creative"),
    "campaignid": ("campaignid",),
    "adgroupid": ("adgroupid",),
}


def attribution_from_url(page_url: str | None) -> dict:
    if not page_url:
        return {}
    try:
        q = parse_qs(urlparse(page_url).query)
    except Exception:
        return {}
    out: dict[str, str] = {}
    for k in _URL_ATTRIBUTION_KEYS:
        vals = q.get(k)
        if vals and vals[0]:
            out[k] = vals[0]
    return out


def _merge_attribution(*dicts: dict | None) -> dict:
    merged: dict = {}
    for d in dicts:
        for k, v in (d or {}).items():
            if v is not None and v != "":
                merged[k] = v
    return merged


def _attribution_to_custom(attribution: dict | None) -> dict:
    a = attribution or {}

    def first(*keys: str) -> str | None:
        for k in keys:
            v = a.get(k)
            if v is not None and str(v) != "":
                return str(v)
        return None

    out: dict[str, str] = {}
    for dest, srcs in _CUSTOM_ATTR_MAP.items():
        v = first(*srcs)
        if v:
            out[dest] = v
    return out


WIDGET_DEFAULTS: dict = {
    "enabled": False,
    "business_name": "",
    "greeting": "Hi there! 👋 Have a question? Leave your info and we'll get back to you.",
    "ack": "Thanks! We got your message and will be in touch shortly.",
    "accent_color": "#16a34a",
    "require_phone": True,
}


def gen_widget_key() -> str:
    return "iw_" + secrets.token_urlsafe(18)


def merge_widget_cfg(stored: dict | None) -> dict:
    cfg = dict(WIDGET_DEFAULTS)
    cfg.update({k: v for k, v in (stored or {}).items() if v is not None})
    return cfg


def sms_consent_text(business_name: str | None, purpose: str) -> str:
    business = (business_name or "").strip() or "this business"
    return (
        f"I agree to receive text messages from {business} about {purpose}. "
        "Message and data rates may apply. Reply STOP to opt out."
    )


def widget_consent_text(cfg: dict) -> str:
    return sms_consent_text(cfg.get("business_name"), "my request")


def public_widget_config(cfg: dict) -> dict:
    return {
        "enabled": bool(cfg.get("enabled")),
        "business_name": cfg.get("business_name") or "",
        "sms_consent_text": widget_consent_text(cfg),
        "greeting": cfg.get("greeting") or WIDGET_DEFAULTS["greeting"],
        "accent_color": cfg.get("accent_color") or WIDGET_DEFAULTS["accent_color"],
        "require_phone": bool(cfg.get("require_phone", True)),
    }


async def resolve_enabled_widget(db: AsyncSession, key: str) -> tuple[Organization, dict] | None:
    if not key:
        return None
    org = (
        await db.execute(
            select(Organization).where(
                Organization.settings["chat_widget"]["widget_key"].astext == key
            )
        )
    ).scalar_one_or_none()
    if org is None:
        return None
    cfg = merge_widget_cfg((org.settings or {}).get("chat_widget"))
    if not cfg.get("enabled"):
        return None
    return (org, cfg)


def _split_name(name: str | None) -> tuple[str | None, str | None]:
    name = (name or "").strip()
    if not name:
        return (None, None)
    parts = name.split(None, 1)
    return (parts[0], parts[1] if len(parts) > 1 else None)


async def ingest_chat_message(
    db: AsyncSession,
    *,
    org: Organization,
    cfg: dict,
    name: str | None,
    phone: str | None,
    email: str | None,
    message: str,
    sms_consent: bool = False,
    page_url: str | None = None,
    session_id: str | None = None,
    attribution: dict | None = None,
) -> dict:
    org_id = org.id
    phone = (phone or "").strip() or None
    email = (email or "").strip() or None
    message = (message or "").strip()
    attribution = _merge_attribution(attribution_from_url(page_url), attribution)
    channel = derive_channel(source="webchat", attribution=attribution)
    attr_custom = _attribution_to_custom(attribution)
    contact: Contact | None = None
    if phone:
        contact = (
            await db.execute(
                select(Contact).where(Contact.org_id == org_id, Contact.phone == phone)
            )
        ).scalar_one_or_none()
    if contact is None and email:
        contact = (
            await db.execute(
                select(Contact).where(Contact.org_id == org_id, Contact.email == email)
            )
        ).scalar_one_or_none()
    first, last = _split_name(name)
    created = False
    if contact is None:
        contact = Contact(
            org_id=org_id,
            first_name=first,
            last_name=last,
            phone=phone,
            email=email,
            source="webchat",
            attribution=attribution or None,
            acquisition_channel=channel,
            custom=attr_custom or None,
            tags=["webchat-lead"],
            created_by="system",
            updated_by="system",
        )
        db.add(contact)
        await db.flush()
        created = True
    else:
        if first and (not contact.first_name):
            contact.first_name = first
        if last and (not contact.last_name):
            contact.last_name = last
        if phone and (not contact.phone):
            contact.phone = phone
        if email and (not contact.email):
            contact.email = email
        if attribution:
            contact.attribution = _merge_attribution(contact.attribution, attribution)
        if (
            channel
            and channel != "direct"
            and (contact.acquisition_channel in (None, "", "direct"))
        ):
            contact.acquisition_channel = channel
        if attr_custom:
            contact.custom = {**(contact.custom or {}), **attr_custom}
        if "webchat-lead" not in (contact.tags or []):
            contact.tags = sorted({*(contact.tags or []), "webchat-lead"})
        await db.flush()
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.org_id == org_id,
                Conversation.contact_id == contact.id,
                Conversation.channel == "webchat",
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(org_id=org_id, contact_id=contact.id, channel="webchat")
        db.add(conv)
        await db.flush()
    activity = await record(
        db,
        org_id=org_id,
        contact_id=contact.id,
        kind="webchat",
        body=message,
        direction="inbound",
        actor="contact",
        conversation_id=conv.id,
        meta={
            "channel": "webchat",
            "sms_consent": bool(phone and sms_consent and phone == contact.phone),
            "reply_phone": phone,
            "name": name or None,
            "page_url": page_url,
            "session_id": session_id,
        },
    )
    db.add(
        ConsentRecord(
            org_id=org_id,
            contact_id=contact.id,
            channel="sms",
            source="chat_widget",
            status="granted" if phone and sms_consent and phone == contact.phone else "denied",
            actor="contact",
            meta={
                "thread": str(conv.id),
                "activity_id": str(activity.id),
                "destination": phone,
                "wording": widget_consent_text(cfg),
            },
        )
    )
    now = datetime.now(timezone.utc)
    conv.last_message_at = now
    conv.last_message_preview = message[:280]
    conv.unread_count = (conv.unread_count or 0) + 1
    await db.flush()
    logger.info(
        "webchat.message org=%s contact=%s conv=%s created=%s chars=%d",
        org_id,
        contact.id,
        conv.id,
        created,
        len(message),
    )
    if created:
        await record(
            db,
            org_id=org_id,
            contact_id=contact.id,
            kind="lead_created",
            body="Web chat lead",
            actor="system",
            meta={"source": "webchat", "page_url": page_url},
        )
        await emit_event(
            db,
            org_id=org_id,
            event="lead_created",
            data={
                "contact_id": str(contact.id),
                "first_name": contact.first_name,
                "last_name": contact.last_name,
                "phone": contact.phone,
                "email": contact.email,
                "source": "webchat",
            },
        )
        await _team_alert(db, org_id, contact)
    return {"ok": True, "created": created, "ack": cfg.get("ack") or WIDGET_DEFAULTS["ack"]}


async def _team_alert(db: AsyncSession, org_id: uuid.UUID, contact: Contact) -> None:
    try:
        tenant = (
            await db.execute(select(Tenant).where(Tenant.org_id == org_id))
        ).scalar_one_or_none()
        if tenant is None:
            return
        alert = (getattr(tenant, "agent_config", None) or {}).get("lead_alert") or {}
        if not (alert.get("enabled") and alert.get("numbers") and alert.get("from_number")):
            return
        from src.integrations.telephony import send_sms as _alert_send_sms

        biz = alert.get("business_name") or "your business"
        nm = (
            " ".join((p for p in [contact.first_name, contact.last_name] if p)).strip()
            or "New lead"
        )
        msg = f"💬 New web-chat lead for {biz}!\n\nName: {nm}\nPhone: {contact.phone or ' - '}\nEmail: {contact.email or ' - '}\n\nReach out fast - it's in your CRM (New Lead)."
        for num in alert["numbers"]:
            try:
                await _alert_send_sms(
                    db=db,
                    location_id=tenant.location_id,
                    to=str(num),
                    body=msg,
                    from_number=alert["from_number"],
                )
            except Exception:
                logger.warning('webchat.alert_sms_failed org=%s', org_id)
    except Exception:
        logger.exception("webchat.alert_block_failed org=%s", org_id)
