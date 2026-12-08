from __future__ import annotations
from hmac import compare_digest
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import Organization
from src.core.models.scheduling import Booking, Calendar, EventType
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.feature_flags import flag_enabled
from src.services.scheduling._lookups import UTC, aware, contact_for_booking, parse_range


def _booking():
    from src.services import booking as booking_service

    return booking_service


class PublicScheduling:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _resources_flag(self, org_id) -> bool:
        organization = (
            await self.db.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        return flag_enabled(organization.settings if organization else None, "calendars.resources")

    async def _active_calendar(self, calendar_slug: str) -> Calendar:
        rows = (
            (
                await self.db.execute(
                    select(Calendar)
                    .where(Calendar.slug == calendar_slug, Calendar.is_active.is_(True))
                    .limit(2)
                )
            )
            .scalars()
            .all()
        )
        if len(rows) != 1:
            raise NotFound("not found")
        return rows[0]

    async def _event_type(self, calendar_slug: str, event_slug: str) -> tuple[Calendar, EventType]:
        calendar = await self._active_calendar(calendar_slug)
        event_type = (
            await self.db.execute(
                select(EventType).where(
                    EventType.calendar_id == calendar.id,
                    EventType.slug == event_slug,
                    EventType.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if event_type is None:
            raise NotFound("not found")
        return (calendar, event_type)

    async def _booking_by_token(
        self, *, reschedule_token: str | None = None, cancel_token: str | None = None
    ) -> Booking:
        conditions = []
        if reschedule_token:
            conditions.append(Booking.reschedule_token == reschedule_token)
        if cancel_token:
            conditions.append(Booking.cancel_token == cancel_token)
        if not conditions:
            raise NotFound("not found")
        booking = (await self.db.execute(select(Booking).where(*conditions))).scalar_one_or_none()
        if booking is None or booking.status == "cancelled":
            raise NotFound("invalid or expired link")
        return booking

    async def manage_info(self, token: str) -> dict:
        booking = (
            await self.db.execute(
                select(Booking).where(
                    (Booking.reschedule_token == token) | (Booking.cancel_token == token)
                )
            )
        ).scalar_one_or_none()
        if booking is None or booking.status == "cancelled":
            raise NotFound("invalid or expired link")
        return {
            "id": str(booking.id),
            "title": booking.title,
            "status": booking.status,
            "start": booking.start_utc.astimezone(UTC).isoformat(),
            "end": booking.end_utc.astimezone(UTC).isoformat(),
            "can_reschedule": bool(booking.reschedule_token and token and compare_digest(booking.reschedule_token.encode(), token.encode())),
            "can_cancel": bool(booking.cancel_token and token and compare_digest(booking.cancel_token.encode(), token.encode())),
        }

    async def reschedule(self, token: str, new_start: datetime) -> dict:
        booking = await self._booking_by_token(reschedule_token=token)
        event_type = (
            await self.db.execute(select(EventType).where(EventType.id == booking.event_type_id))
        ).scalar_one_or_none()
        calendar = (
            await self.db.execute(select(Calendar).where(Calendar.id == booking.calendar_id))
        ).scalar_one_or_none()
        if event_type is None or calendar is None:
            raise NotFound("not found")
        if not event_type.allow_reschedule:
            raise Forbidden("reschedule not allowed")
        contact = await contact_for_booking(self.db, booking)
        try:
            await _booking().reschedule_booking(
                self.db,
                booking=booking,
                cal=calendar,
                event_type=event_type,
                new_start=aware(new_start),
                contact=contact,
                notify=True,
                presented_token=token,
            )
        except ValueError as exc:
            raise Conflict("slot no longer available") from exc
        return {
            "id": str(booking.id),
            "start": booking.start_utc.astimezone(UTC).isoformat(),
            "reschedule_token": booking.reschedule_token,
        }

    async def cancel(self, token: str) -> dict:
        booking = await self._booking_by_token(cancel_token=token)
        event_type = (
            await self.db.execute(select(EventType).where(EventType.id == booking.event_type_id))
        ).scalar_one_or_none()
        if event_type is not None and (not event_type.allow_cancel):
            raise Forbidden("cancellation not allowed")
        contact = await contact_for_booking(self.db, booking)
        await _booking().cancel_booking(
            self.db, booking=booking, contact=contact, notify=True, presented_token=token
        )
        return {"id": str(booking.id), "status": "cancelled"}

    async def calendar_info(self, calendar_slug: str) -> dict:
        calendar = await self._active_calendar(calendar_slug)
        event_types = (
            (
                await self.db.execute(
                    select(EventType)
                    .where(EventType.calendar_id == calendar.id, EventType.is_active.is_(True))
                    .order_by(EventType.created_at)
                )
            )
            .scalars()
            .all()
        )
        return {
            "calendar": {
                "name": calendar.name,
                "slug": calendar.slug,
                "description": calendar.description,
                "widget_config": calendar.widget_config,
            },
            "event_types": [
                {
                    "name": event.name,
                    "slug": event.slug,
                    "description": event.description,
                    "duration_min": event.duration_min,
                }
                for event in event_types
            ],
        }

    async def _consent_text(self, org_id):
        from src.services.chat_widget import sms_consent_text
        org = await self.db.get(Organization, org_id)
        name = org.name if org else ""
        return sms_consent_text(name, "this booking")

    async def event_info(self, calendar_slug: str, event_slug: str) -> dict:
        calendar, event_type = await self._event_type(calendar_slug, event_slug)
        return {
            "sms_consent_text": await self._consent_text(calendar.org_id),
            "calendar": {
                "name": calendar.name,
                "slug": calendar.slug,
                "description": calendar.description,
                "widget_config": calendar.widget_config,
            },
            "event_type": {
                "name": event_type.name,
                "slug": event_type.slug,
                "description": event_type.description,
                "duration_min": event_type.duration_min,
                "form_fields": event_type.form_fields,
                "location_config": event_type.location_config,
                "allow_reschedule": event_type.allow_reschedule,
                "allow_cancel": event_type.allow_cancel,
            },
        }

    async def slots(self, calendar_slug: str, event_slug: str, from_: str, to: str) -> list[dict]:
        calendar, event_type = await self._event_type(calendar_slug, event_slug)
        start, end = parse_range(from_, to)
        slots = await _booking().compute_available_slots(
            self.db,
            cal=calendar,
            event_type=event_type,
            range_start=start,
            range_end=end,
            apply_resources=await self._resources_flag(calendar.org_id),
        )
        return [
            {"start": slot["start"], "end": slot["end"], "seats_remaining": slot["seats_remaining"]}
            for slot in slots
        ]

    async def book(
        self,
        calendar_slug: str,
        event_slug: str,
        *,
        start: datetime,
        name: str | None,
        email: str | None,
        phone: str | None,
        timezone_name: str,
        form_data: dict | None,
        sms_consent: bool = False,
        sms_consent_text: str | None = None,
    ) -> dict:
        calendar, event_type = await self._event_type(calendar_slug, event_slug)
        contact = await _booking().resolve_or_create_contact(
            self.db, org_id=calendar.org_id, name=name, email=email, phone=phone
        )
        if contact is None:
            raise InvalidInput("name+email or phone required")
        wording = None
        if sms_consent:
            wording = await self._consent_text(calendar.org_id)
            if not phone or not contact.phone or _booking().norm_phone(phone) != contact.phone or wording != sms_consent_text:
                raise InvalidInput("Confirm the phone number and current booking consent text")
        try:
            booking = await _booking().create_booking(
                self.db,
                org_id=calendar.org_id,
                cal=calendar,
                event_type=event_type,
                contact=contact,
                start=aware(start),
                timezone_name=timezone_name,
                source="public",
                sms_consent_wording=wording,
                form_data=form_data,
                notify=True,
                apply_resources=await self._resources_flag(calendar.org_id),
            )
        except ValueError as exc:
            raise Conflict("slot no longer available") from exc
        return {
            "id": str(booking.id),
            "start": booking.start_utc.astimezone(UTC).isoformat(),
            "end": booking.end_utc.astimezone(UTC).isoformat(),
            "reschedule_token": booking.reschedule_token,
            "cancel_token": booking.cancel_token,
        }
