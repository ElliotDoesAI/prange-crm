from __future__ import annotations
import logging
import re
import uuid
from typing import Any
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity
from src.core.models.crm import Contact, Tenant
from src.core.models.organization import Organization
from src.services._errors import BadRequest, NotFound
from src.services.acquisition_channel import derive_channel
from src.services.automations import emit_event
from src.services.timeline import record

logger = logging.getLogger(__name__)
_ATTRIBUTION_KEYS = (
    "fbclid",
    "fbc",
    "fbp",
    "client_ip",
    "client_ua",
    "event_id",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "ad_id",
    "adset_id",
    "adset_name",
    "site_source_name",
    "gclid",
    "gbraid",
    "wbraid",
    "keyword",
    "creative",
    "matchtype",
    "device",
    "network",
    "placement",
    "adgroupid",
    "campaignid",
    "landing_url",
    "landing_page",
    "referrer",
    "first_seen_at",
)


def _attribution_to_custom(attribution: dict | None) -> dict:
    a = attribution or {}

    def first(*keys: str) -> str | None:
        for key in keys:
            value = a.get(key)
            if value is not None and str(value) != "":
                return str(value)
        return None

    out: dict[str, str] = {}
    mapping = {
        "gclid": ("gclid",),
        "gbraid": ("gbraid",),
        "wbraid": ("wbraid",),
        "fbclid": ("fbclid",),
        "utm_source": ("utm_source",),
        "utm_medium": ("utm_medium",),
        "utm_campaign": ("utm_campaign",),
        "keyword": ("keyword", "utm_term"),
        "ad": ("creative", "utm_content", "ad_id"),
        "adgroupid": ("adgroupid",),
        "campaignid": ("campaignid",),
        "matchtype": ("matchtype",),
        "device": ("device",),
        "network": ("network",),
        "placement": ("placement",),
        "landing_page": ("landing_page", "landing_url"),
        "referrer": ("referrer",),
    }
    for dest, srcs in mapping.items():
        value = first(*srcs)
        if value:
            out[dest] = value
    return out


def _slug_tag(value: str) -> str:
    slug = re.sub("[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug[:60]


def _source_tags(attribution: dict | None) -> list[str]:
    a = attribution or {}
    src = str(a.get("utm_source") or "").lower()
    tags: list[str] = []
    if (
        a.get("gclid")
        or a.get("gbraid")
        or a.get("wbraid")
        or (src in ("google", "google-ads", "googleads"))
    ):
        tags.append("source-google-ads")
    elif a.get("fbclid") or src in ("meta", "facebook", "instagram", "ig", "fb"):
        tags.append("source-meta")
    else:
        tags.append("source-website")
    camp = str(a.get("utm_campaign") or "").strip()
    if camp:
        slug = _slug_tag(camp)
        if slug:
            tags.append(f"campaign-{slug}")
    return tags


def _merge_attribution(existing: dict | None, incoming: dict | None) -> dict:
    merged = dict(existing or {})
    for key in _ATTRIBUTION_KEYS:
        value = (incoming or {}).get(key)
        if value is not None and value != "":
            merged[key] = value
    return merged


def _merge_quiz(existing: dict | None, quiz: dict | None) -> dict:
    merged = dict(existing or {})
    for key, value in (quiz or {}).items():
        if value is not None and value != "":
            merged[key] = value
    return merged


def _call_body(meta: dict) -> str:
    direction = meta.get("direction") or "outbound"
    dur = meta.get("duration_sec")
    parts = [f"{('Inbound' if direction == 'inbound' else 'Outbound')} call"]
    if isinstance(dur, int):
        parts.append(f"{dur}s")
    if meta.get("disposition"):
        parts.append(str(meta["disposition"]))
    if meta.get("ai_summary"):
        summary = str(meta["ai_summary"]).strip().splitlines()[0]
        parts.append(summary[:140])
    return " · ".join(parts)


class IntegrationWebhooks:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def ingest_funnel_lead(self, payload: Any) -> dict[str, Any]:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.location_id == payload.location_id))
        ).scalar_one_or_none()
        if not tenant:
            raise NotFound("unknown location_id")
        org_id = tenant.org_id
        if payload.event_id:
            dupe = (
                await self.db.execute(
                    select(Activity.id).where(
                        Activity.org_id == org_id,
                        Activity.kind == "lead_created",
                        Activity.meta["event_id"].astext == payload.event_id,
                    )
                )
            ).scalar_one_or_none()
            if dupe:
                return {"ok": True, "deduped": True}
        contact: Contact | None = None
        if payload.phone:
            contact = (
                await self.db.execute(
                    select(Contact).where(Contact.org_id == org_id, Contact.phone == payload.phone)
                )
            ).scalar_one_or_none()
        if contact is None and payload.email:
            contact = (
                await self.db.execute(
                    select(Contact).where(Contact.org_id == org_id, Contact.email == payload.email)
                )
            ).scalar_one_or_none()
        attr_custom = _attribution_to_custom(payload.attribution)
        src_tags = _source_tags(payload.attribution)
        extra_tags = {"test-lead"} if payload.test else set()
        created = False
        if contact is None:
            merged_attr = _merge_attribution(None, payload.attribution)
            merged_custom = {**_merge_quiz(None, payload.quiz), **attr_custom}
            contact = Contact(
                org_id=org_id,
                first_name=payload.first_name,
                last_name=payload.last_name,
                phone=payload.phone,
                email=payload.email,
                source="funnel",
                attribution=merged_attr,
                acquisition_channel=derive_channel(
                    source="funnel", attribution=merged_attr, custom=payload.quiz
                ),
                custom=merged_custom or None,
                tags=sorted({"funnel-lead", *src_tags, *extra_tags}),
                notes=payload.notes or None,
                created_by="system",
                updated_by="system",
            )
            self.db.add(contact)
            await self.db.flush()
            created = True
        else:
            if payload.first_name and (not contact.first_name):
                contact.first_name = payload.first_name
            if payload.last_name and (not contact.last_name):
                contact.last_name = payload.last_name
            if payload.email and (not contact.email):
                contact.email = payload.email
            contact.attribution = _merge_attribution(contact.attribution, payload.attribution)
            merged_custom = _merge_quiz(contact.custom, payload.quiz)
            merged_custom.update(attr_custom)
            contact.custom = merged_custom or None
            if src_tags or extra_tags:
                contact.tags = sorted(
                    {*(contact.tags or []), "funnel-lead", *src_tags, *extra_tags}
                )
            if payload.notes and (not contact.notes):
                contact.notes = payload.notes
            await self.db.flush()
        await record(
            self.db,
            org_id=org_id,
            contact_id=contact.id,
            kind="lead_created",
            body="Funnel lead",
            actor="system",
            meta={
                "event_id": payload.event_id,
                "source": "funnel",
                "attribution": _merge_attribution(None, payload.attribution),
                **({"quiz": payload.quiz} if payload.quiz else {}),
            },
        )
        logger.info(
            "funnel_lead.upserted loc=%s org=%s contact=%s created=%s event=%s",
            payload.location_id,
            org_id,
            contact.id,
            created,
            payload.event_id,
        )
        if created and (not payload.test):
            await emit_event(
                self.db,
                org_id=org_id,
                event="lead_created",
                data={
                    "contact_id": str(contact.id),
                    "first_name": contact.first_name,
                    "last_name": contact.last_name,
                    "phone": contact.phone,
                    "email": contact.email,
                    "source": contact.source,
                },
            )
            try:
                alert = (getattr(tenant, "agent_config", None) or {}).get("lead_alert") or {}
                if alert.get("enabled") and alert.get("numbers") and alert.get("from_number"):
                    from src.integrations.telephony import send_sms as _alert_send_sms

                    biz = alert.get("business_name") or "your business"
                    name = (
                        " ".join((p for p in [contact.first_name, contact.last_name] if p)).strip()
                        or "New lead"
                    )
                    msg = f"🌱 New lead for {biz}!\n\nName: {name}\nPhone: {contact.phone or ' - '}\nEmail: {contact.email or ' - '}\n\nReach out fast - it's in your CRM (New Lead)."
                    for num in alert["numbers"]:
                        try:
                            await _alert_send_sms(
                                db=self.db,
                                location_id=tenant.location_id,
                                to=str(num),
                                body=msg,
                                from_number=alert["from_number"],
                            )
                        except Exception:
                            logger.warning('funnel_lead.alert_sms_failed org=%s', org_id)
            except Exception:
                logger.exception(
                    "funnel_lead.alert_block_failed org=%s contact=%s", org_id, contact.id
                )
            try:
                from src.services.team_chat_notify import notify_team

                name = (
                    " ".join((p for p in [contact.first_name, contact.last_name] if p)).strip()
                    or "New lead"
                )
                await notify_team(
                    channel="meta-notifications",
                    text=f"🌱 New funnel lead: {name}\nPhone: {contact.phone or ' - '} · Email: {contact.email or ' - '} · Source: {contact.source or 'funnel'}",
                    username="funnel",
                )
            except Exception:
                logger.exception(
                    "funnel_lead.native_mirror_failed org=%s contact=%s", org_id, contact.id
                )
        return {
            "ok": True,
            "contact_id": str(contact.id),
            "org_id": str(org_id),
            "created": created,
        }

    async def ingest_bridge_call(self, payload: Any) -> dict[str, Any]:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.location_id == payload.location_id))
        ).scalar_one_or_none()
        if not tenant:
            raise NotFound("unknown location_id")
        org_id = tenant.org_id
        contact: Contact | None = None
        if payload.contact_id:
            try:
                cid = uuid.UUID(payload.contact_id)
            except ValueError:
                cid = None
            if cid:
                contact = (
                    await self.db.execute(
                        select(Contact).where(Contact.org_id == org_id, Contact.id == cid)
                    )
                ).scalar_one_or_none()
        if contact is None:
            for num in (payload.to_number, payload.from_number):
                if not num:
                    continue
                contact = (
                    await self.db.execute(
                        select(Contact).where(Contact.org_id == org_id, Contact.phone == num)
                    )
                ).scalar_one_or_none()
                if contact:
                    break
        rep_actor: str | None = None
        placed_by: dict | None = None
        if payload.rep_user_id:
            try:
                rep_actor = f"user:{uuid.UUID(payload.rep_user_id)}"
            except ValueError:
                rep_actor = None
            if rep_actor:
                placed_by = {
                    "type": "user",
                    "id": payload.rep_user_id,
                    "name": payload.rep_name or None,
                }
        incoming = {
            k: v
            for k, v in {
                "direction": payload.direction,
                "status": payload.status,
                "duration_sec": payload.duration_sec,
                "transcript": payload.transcript,
                "ai_summary": payload.ai_summary,
                "disposition": payload.disposition,
                "hangup_cause": payload.hangup_cause,
                "from_number": payload.from_number,
                "to_number": payload.to_number,
                "rep_user_id": payload.rep_user_id,
                "rep_name": payload.rep_name,
                "rep_email": payload.rep_email,
                "placed_by": placed_by,
            }.items()
            if v is not None
        }
        act = (
            await self.db.execute(
                select(Activity)
                .where(
                    Activity.org_id == org_id,
                    Activity.kind == "call",
                    Activity.provider_message_id == payload.call_control_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        created = False
        if act is None:
            meta = {**incoming, "last_event": payload.event}
            act = Activity(
                org_id=org_id,
                contact_id=contact.id if contact else None,
                kind="call",
                direction=payload.direction or "outbound",
                body=_call_body(meta),
                actor=rep_actor or "system",
                provider_message_id=payload.call_control_id,
                meta=meta,
            )
            self.db.add(act)
            created = True
        else:
            existing_meta = act.meta or {}
            meta = {**existing_meta, **incoming, "last_event": payload.event}
            act.meta = meta
            act.body = _call_body(meta)
            if contact and act.contact_id is None:
                act.contact_id = contact.id
            if payload.direction:
                act.direction = payload.direction
            if rep_actor and act.actor in (None, "", "system"):
                act.actor = rep_actor
        await self.db.flush()
        logger.info(
            "bridge_call.%s loc=%s call=%s contact=%s created=%s",
            payload.event,
            payload.location_id,
            payload.call_control_id[:16],
            contact.id if contact else None,
            created,
        )
        return {"ok": True, "activity_id": str(act.id), "created": created}

    async def org_id_for_location(self, location_id: str) -> uuid.UUID:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.location_id == location_id))
        ).scalar_one_or_none()
        if not tenant:
            raise NotFound("unknown location_id")
        return tenant.org_id

    async def resolve_org(self, org_id: uuid.UUID | str) -> uuid.UUID:
        """Validate a caller-supplied org id for the direct-org identity path."""
        try:
            resolved = org_id if isinstance(org_id, uuid.UUID) else uuid.UUID(str(org_id))
        except (ValueError, AttributeError, TypeError):
            raise BadRequest("org_id must be a UUID")
        org = (
            await self.db.execute(select(Organization).where(Organization.id == resolved))
        ).scalar_one_or_none()
        if org is None or getattr(org, "deactivated_at", None) is not None:
            raise NotFound("unknown org")
        return resolved

    async def contact_by_identity(
        self, *, org_id: uuid.UUID, email: str | None, phone: str | None
    ) -> dict[str, Any]:
        if not email and (not phone):
            raise BadRequest("email or phone required")
        conds = []
        if email:
            conds.append(Contact.email == email)
        if phone:
            conds.append(Contact.phone == phone)
        contact = (
            (
                await self.db.execute(
                    select(Contact)
                    .where(Contact.org_id == org_id, or_(*conds))
                    .order_by(Contact.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        if contact is None:
            raise NotFound("contact not found")
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == contact.org_id))
        ).scalar_one_or_none()
        return {
            "contact_id": contact.id,
            "org_id": contact.org_id,
            "location_id": tenant.location_id if tenant else None,
            "attribution": contact.attribution,
            "created_at": contact.created_at.isoformat() if contact.created_at else None,
        }
