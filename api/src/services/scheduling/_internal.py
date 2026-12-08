from __future__ import annotations
import uuid
from datetime import datetime, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact
from src.core.models.scheduling import Booking, Calendar, EventType
from src.services._errors import BadRequest, Conflict, Forbidden, InvalidInput, NotFound
from src.services.scheduling._engine import engine_for_org
from src.services.scheduling._lookups import UTC, contact_for_booking, tenant_for_org

MAX_RANGE_DAYS = 14


def _booking():
    from src.services import booking as booking_service

    return booking_service


class InternalScheduling:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def parse_iso(self, value: str, *, default: datetime | None = None) -> datetime:
        if not value:
            if default is not None:
                return default
            raise BadRequest("missing datetime")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise BadRequest(f"bad datetime: {value}") from exc
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    async def _require_native(self, org_id: uuid.UUID):
        tenant = await tenant_for_org(self.db, org_id)
        engine = engine_for_org(tenant)
        if engine != "native":
            raise Conflict("org uses calcom engine")
        return (tenant, engine)

    async def _resolve_event_type(
        self, org_id: uuid.UUID, event_type_slug: str | None, event_type_id: str | None
    ) -> tuple[Calendar, EventType]:
        event_type: EventType | None = None
        if event_type_id:
            try:
                event_type = (
                    await self.db.execute(
                        select(EventType).where(
                            EventType.id == uuid.UUID(event_type_id), EventType.org_id == org_id
                        )
                    )
                ).scalar_one_or_none()
            except ValueError:
                event_type = None
        if event_type is None and event_type_slug:
            event_type = (
                await self.db.execute(
                    select(EventType).where(
                        EventType.org_id == org_id,
                        EventType.slug == event_type_slug.lower(),
                        EventType.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
        if event_type is None:
            event_type = (
                (
                    await self.db.execute(
                        select(EventType)
                        .where(EventType.org_id == org_id, EventType.is_active.is_(True))
                        .order_by(EventType.created_at)
                    )
                )
                .scalars()
                .first()
            )
        if event_type is None:
            raise NotFound("no event type configured")
        calendar = (
            await self.db.execute(
                select(Calendar).where(
                    Calendar.id == event_type.calendar_id, Calendar.org_id == org_id
                )
            )
        ).scalar_one_or_none()
        if calendar is None:
            raise NotFound("calendar not found")
        return (calendar, event_type)

    async def _contact_by_phone(self, org_id: uuid.UUID, phone: str | None) -> Contact | None:
        if not phone:
            return None
        normalized = _booking().norm_phone(phone)
        if not normalized:
            return None
        return (
            (
                await self.db.execute(
                    select(Contact)
                    .where(Contact.org_id == org_id, Contact.phone == normalized)
                    .order_by(Contact.created_at.desc())
                )
            )
            .scalars()
            .first()
        )

    async def _latest_active_booking(
        self, org_id: uuid.UUID, contact_id: uuid.UUID
    ) -> Booking | None:
        return (
            (
                await self.db.execute(
                    select(Booking)
                    .where(
                        Booking.org_id == org_id,
                        Booking.contact_id == contact_id,
                        Booking.status.in_(("confirmed", "rescheduled")),
                    )
                    .order_by(Booking.start_utc.desc())
                )
            )
            .scalars()
            .first()
        )

    async def resolve_booking(
        self, org_id: uuid.UUID, booking_id: str | None, contact_id: str | None, phone: str | None
    ) -> Booking:
        if booking_id:
            try:
                booking = (
                    await self.db.execute(
                        select(Booking).where(
                            Booking.id == uuid.UUID(booking_id), Booking.org_id == org_id
                        )
                    )
                ).scalar_one_or_none()
            except ValueError:
                booking = None
            if booking is None or booking.status == "cancelled":
                raise NotFound("booking not found")
            return booking
        contact: Contact | None = None
        if contact_id:
            try:
                contact = (
                    await self.db.execute(
                        select(Contact).where(
                            Contact.id == uuid.UUID(contact_id), Contact.org_id == org_id
                        )
                    )
                ).scalar_one_or_none()
            except ValueError:
                contact = None
        if contact is None:
            contact = await self._contact_by_phone(org_id, phone)
        if contact is None:
            raise NotFound("contact not found")
        booking = await self._latest_active_booking(org_id, contact.id)
        if booking is None:
            raise NotFound("no active booking for contact")
        return booking

    async def slots(
        self,
        *,
        org_id: uuid.UUID,
        event_type_slug: str | None,
        event_type_id: str | None,
        from_iso: str | None,
        to_iso: str | None,
    ) -> dict:
        tenant = await tenant_for_org(self.db, org_id)
        engine = engine_for_org(tenant)
        if engine != "native":
            return {"engine": engine, "slots": []}
        calendar, event_type = await self._resolve_event_type(
            org_id, event_type_slug, event_type_id
        )
        now = datetime.now(UTC)
        start_dt = self.parse_iso(from_iso, default=now) if from_iso else now
        end_dt = (
            self.parse_iso(to_iso, default=now + timedelta(days=5))
            if to_iso
            else now + timedelta(days=5)
        )
        range_start = start_dt.astimezone(UTC).date()
        range_end = end_dt.astimezone(UTC).date()
        if (range_end - range_start).days > MAX_RANGE_DAYS:
            range_end = range_start + timedelta(days=MAX_RANGE_DAYS)
        slots = await _booking().compute_available_slots(
            self.db,
            cal=calendar,
            event_type=event_type,
            range_start=range_start,
            range_end=range_end,
            now=now,
        )
        return {
            "engine": "native",
            "event_type_id": str(event_type.id),
            "event_type_slug": event_type.slug,
            "slots": [slot["start"] for slot in slots],
            "slot_details": slots,
        }

    async def book(
        self,
        *,
        org_id: uuid.UUID,
        start_iso: str,
        event_type_slug: str | None,
        event_type_id: str | None,
        contact_id: str | None,
        name: str | None,
        email: str | None,
        phone: str | None,
        intent: str | None,
        timezone_name: str,
        notify: bool,
    ) -> dict:
        await self._require_native(org_id)
        calendar, event_type = await self._resolve_event_type(
            org_id, event_type_slug, event_type_id
        )
        contact: Contact | None = None
        if contact_id:
            try:
                contact = (
                    await self.db.execute(
                        select(Contact).where(
                            Contact.id == uuid.UUID(contact_id), Contact.org_id == org_id
                        )
                    )
                ).scalar_one_or_none()
            except ValueError:
                contact = None
        if contact is None:
            contact = await _booking().resolve_or_create_contact(
                self.db, org_id=org_id, name=name, email=email, phone=phone
            )
        if contact is None:
            raise InvalidInput("contact name+phone/email required")
        try:
            booking = await _booking().create_booking(
                self.db,
                org_id=org_id,
                cal=calendar,
                event_type=event_type,
                contact=contact,
                start=self.parse_iso(start_iso),
                timezone_name=timezone_name,
                source="voice-agent",
                form_data={"intent": intent} if intent else None,
                notify=notify,
            )
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        return {
            "engine": "native",
            "booking_id": str(booking.id),
            "contact_id": str(contact.id),
            "start": booking.start_utc.astimezone(UTC).isoformat(),
            "end": booking.end_utc.astimezone(UTC).isoformat(),
            "reschedule_token": booking.reschedule_token,
            "cancel_token": booking.cancel_token,
        }

    async def reschedule(
        self,
        *,
        org_id: uuid.UUID,
        new_start_iso: str,
        booking_id: str | None,
        contact_id: str | None,
        phone: str | None,
        notify: bool,
    ) -> dict:
        await self._require_native(org_id)
        booking = await self.resolve_booking(org_id, booking_id, contact_id, phone)
        event_type = (
            await self.db.execute(select(EventType).where(EventType.id == booking.event_type_id))
        ).scalar_one_or_none()
        calendar = (
            await self.db.execute(select(Calendar).where(Calendar.id == booking.calendar_id))
        ).scalar_one_or_none()
        if event_type is None or calendar is None:
            raise NotFound("booking calendar missing")
        if not event_type.allow_reschedule:
            raise Forbidden("reschedule not allowed")
        contact = await contact_for_booking(self.db, booking)
        try:
            await _booking().reschedule_booking(
                self.db,
                booking=booking,
                cal=calendar,
                event_type=event_type,
                new_start=self.parse_iso(new_start_iso),
                contact=contact,
                notify=notify,
                presented_token=None,
            )
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        return {
            "engine": "native",
            "booking_id": str(booking.id),
            "start": booking.start_utc.astimezone(UTC).isoformat(),
            "status": booking.status,
            "reschedule_token": booking.reschedule_token,
        }

    async def cancel(
        self,
        *,
        org_id: uuid.UUID,
        booking_id: str | None,
        contact_id: str | None,
        phone: str | None,
        notify: bool,
    ) -> dict:
        await self._require_native(org_id)
        booking = await self.resolve_booking(org_id, booking_id, contact_id, phone)
        event_type = (
            await self.db.execute(select(EventType).where(EventType.id == booking.event_type_id))
        ).scalar_one_or_none()
        if event_type is not None and (not event_type.allow_cancel):
            raise Forbidden("cancellation not allowed")
        contact = await contact_for_booking(self.db, booking)
        await _booking().cancel_booking(
            self.db, booking=booking, contact=contact, notify=notify, presented_token=None
        )
        return {"engine": "native", "booking_id": str(booking.id), "status": "cancelled"}
