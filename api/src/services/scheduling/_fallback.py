from __future__ import annotations
import hashlib
import hmac
import logging
import uuid
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.activity import Activity
from src.core.models.crm import Contact, Tenant
from src.core.scope import Scope
from src.services._errors import BadGateway, Forbidden, NotFound, ServiceUnavailable
from src.services.scheduling._schedule_read import AppointmentRow, list_appointments
from src.services.automation_actions import cancel_scheduled_by_key
from src.services.automations import emit_event
from src.services.timeline import record

logger = logging.getLogger(__name__)


def _norm_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join((char for char in raw if char.isdigit() or char == "+"))
    if digits and (not digits.startswith("+")) and (len(digits) == 10):
        digits = "+1" + digits
    return digits or None


async def _resolve_contact(
    db: AsyncSession, email: str | None, phone: str | None
) -> Contact | None:
    conditions = []
    if email:
        conditions.append(Contact.email == email)
    if phone:
        conditions.append(Contact.phone == phone)
    if not conditions:
        return None
    return (
        (
            await db.execute(
                select(Contact).where(or_(*conditions)).order_by(Contact.created_at.desc())
            )
        )
        .scalars()
        .first()
    )


async def _default_org_id(db: AsyncSession) -> uuid.UUID | None:
    location = (settings.calcom_default_location_id or "").strip()
    if not location:
        return None
    tenant = (
        await db.execute(select(Tenant).where(Tenant.location_id == location))
    ).scalar_one_or_none()
    return tenant.org_id if tenant else None


async def _booking_side_effects(
    db: AsyncSession,
    *,
    trigger: str,
    org_id: uuid.UUID,
    contact_id: uuid.UUID | None,
    uid: str,
    title: str,
    start: str | None,
    end: str | None,
    tz: str | None = None,
) -> None:
    event_map = {
        "BOOKING_CREATED": "appointment_booked",
        "BOOKING_RESCHEDULED": "appointment_rescheduled",
        "BOOKING_CANCELLED": "appointment_canceled",
    }
    event = event_map.get(trigger)
    if event in ("appointment_rescheduled", "appointment_canceled"):
        try:
            canceled = await cancel_scheduled_by_key(
                db, org_id=org_id, dedupe_key=f"appt:{uid}", prefix=True
            )
            if canceled:
                logger.info(
                    "calcom.cascade.canceled uid=%s rows=%s trigger=%s", uid, canceled, trigger
                )
        except Exception as exc:
            logger.warning("calcom.cascade.error uid=%s %s", uid, type(exc).__name__)
    if event:
        await emit_event(
            db,
            org_id=org_id,
            event=event,
            data={
                "contact_id": str(contact_id) if contact_id else None,
                "uid": uid,
                "title": title,
                "start": start,
                "end": end,
                "tz": tz,
            },
        )


async def ingest_calcom_webhook(
    db: AsyncSession, *, raw: bytes, signature: str | None, body: dict
) -> dict:
    secret = (settings.calcom_webhook_secret or "").strip()
    if not secret:
        logger.error("calcom.webhook.rejected reason=no_secret_configured")
        raise ServiceUnavailable("webhook secret not configured")
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise Forbidden("bad signature")
    trigger = body.get("triggerEvent") or ""
    payload = body.get("payload") or {}
    uid = payload.get("uid") or payload.get("bookingId")
    if not uid:
        return {"ok": True, "skipped": "no uid"}
    attendees = payload.get("attendees") or []
    attendee = attendees[0] if attendees else {}
    email = (attendee.get("email") or "").strip().lower() or None
    raw_phone = attendee.get("phoneNumber")
    if not raw_phone:
        response_phone = (payload.get("responses") or {}).get("phone")
        if isinstance(response_phone, dict):
            raw_phone = response_phone.get("value")
        elif isinstance(response_phone, str):
            raw_phone = response_phone
    phone = _norm_phone(raw_phone)
    title = payload.get("title") or payload.get("eventTitle") or "Appointment"
    start = payload.get("startTime")
    end = payload.get("endTime")
    tz = attendee.get("timeZone") or payload.get("timeZone")
    status_map = {
        "BOOKING_CREATED": "confirmed",
        "BOOKING_RESCHEDULED": "rescheduled",
        "BOOKING_CANCELLED": "cancelled",
    }
    new_status = status_map.get(trigger, trigger.lower() or "unknown")
    marker = f"cal:{uid}"
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == marker))
    ).scalar_one_or_none()
    if existing is not None:
        logger.info("calcom.webhook.replay_refused uid=%s", uid)
        raise Forbidden("replay refused")
    contact = await _resolve_contact(db, email, phone)
    if contact is not None:
        org_id = contact.org_id
    else:
        org_id = await _default_org_id(db)
        if org_id is None:
            logger.warning('calcom.webhook.no_org uid=%s', uid)
            return {"ok": True, "skipped": "no contact match and no default org"}
        if email or phone:
            contact = Contact(
                org_id=org_id,
                first_name=(attendee.get("name") or "").split(" ")[0] or None,
                last_name=" ".join((attendee.get("name") or "").split(" ")[1:]) or None,
                email=email,
                phone=phone,
                source="calcom-booking",
                created_by="system",
                updated_by="system",
            )
            db.add(contact)
            await db.flush()
    activity = await record(
        db,
        org_id=org_id,
        contact_id=contact.id if contact else None,
        kind="appointment",
        body=title,
        actor="system",
        provider_message_id=marker,
        meta={
            "uid": uid,
            "status": new_status,
            "start": start,
            "end": end,
            "attendee_email": email,
            "attendee_name": attendee.get("name"),
            "event_type": payload.get("type") or payload.get("eventType"),
        },
    )
    logger.info("calcom.webhook.created uid=%s activity=%s org=%s", uid, activity.id, org_id)
    await _booking_side_effects(
        db,
        trigger=trigger,
        org_id=org_id,
        contact_id=contact.id if contact else None,
        uid=str(uid),
        title=title,
        start=start,
        end=end,
        tz=tz,
    )
    return {"ok": True, "activity_id": str(activity.id)}


async def calcom_slots(*, event_type: str, from_: str, to: str, timezone: str) -> dict:
    from src.integrations.calcom import CalcomError, get_slots

    try:
        return await get_slots(
            event_type_slug=event_type, start_iso=from_, end_iso=to, timezone=timezone
        )
    except CalcomError as exc:
        raise BadGateway(str(exc)) from exc


async def calcom_book(
    scope: Scope,
    *,
    contact_id: uuid.UUID,
    start: str,
    event_type: str,
    notes: str,
    timezone_name: str,
) -> dict:
    from src.integrations.calcom import CalcomError, create_booking

    contact = (
        await scope.db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.org_id == scope.organization_id)
        )
    ).scalar_one_or_none()
    if not contact:
        raise NotFound("contact not found")
    email = contact.email or f"{(contact.phone or 'lead').lstrip('+')}@example.com"
    try:
        booking = await create_booking(
            event_type_slug=event_type,
            start_iso=start,
            name=contact.full_name,
            email=email,
            phone=contact.phone,
            notes=notes,
            timezone=timezone_name,
        )
    except CalcomError as exc:
        raise BadGateway(str(exc)) from exc
    return {
        "ok": True,
        "uid": booking.get("uid"),
        "title": booking.get("title"),
        "start": booking.get("startTime") or booking.get("start"),
        "end": booking.get("endTime") or booking.get("end"),
    }
