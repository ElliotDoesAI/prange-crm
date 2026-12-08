from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import select
from src.core.models.crm import Contact
from src.core.models.scheduling import BOOKING_STATUSES, Booking
from src.core.scope import Scope
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.feature_flags import flag_enabled
from src.services.scheduling._lookups import (
    aware,
    contact_for_booking,
    parse_instant,
    parse_range,
    require_booking,
    require_calendar,
    require_event_type,
)

SETTABLE_STATUSES = ("no_show", "showed", "confirmed")


def _booking():
    from src.services import booking as booking_service

    return booking_service


class BookingWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _resources_flag(self) -> bool:
        return flag_enabled(self.scope.organization.settings, "calendars.resources")

    async def _visible_booking(self, booking_id: uuid.UUID) -> Booking:
        booking = await require_booking(self.db, self.scope.organization_id, booking_id)
        if self.scope.viewer.restricts_assigned_data and booking.contact_id is not None:
            contact = await contact_for_booking(self.db, booking)
            if contact is None or not self.scope.can_see(contact.assigned_to):
                raise NotFound("booking not found")
        return booking

    async def slots(
        self,
        event_type_id: uuid.UUID,
        from_: str,
        to: str,
        exclude_booking_id: uuid.UUID | None = None,
    ) -> list[dict]:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        calendar = await require_calendar(
            self.db, self.scope.organization_id, event_type.calendar_id
        )
        start, end = parse_range(from_, to)
        exclude: uuid.UUID | None = None
        host_id: uuid.UUID | None = None
        if exclude_booking_id is not None:
            booking = await self._visible_booking(exclude_booking_id)
            if booking.event_type_id != event_type.id or booking.calendar_id != calendar.id:
                raise InvalidInput("excluded booking is not on this event type")
            if not event_type.allow_reschedule:
                raise Forbidden("reschedule not allowed for this event type")
            if booking.status == "cancelled":
                raise InvalidInput("cancelled bookings cannot be rescheduled")
            exclude = booking.id
            host_id = booking.assigned_member_user_id
        slots = await _booking().compute_available_slots(
            self.db,
            cal=calendar,
            event_type=event_type,
            range_start=start,
            range_end=end,
            apply_resources=self._resources_flag(),
            exclude_booking_id=exclude,
        )
        kept: list[dict] = slots
        if host_id is not None:
            host = str(host_id)
            kept = []
            for slot in slots:
                members = [member for member in slot.get("member_ids") or [] if member == host]
                if not members:
                    continue
                kept.append({**slot, "member_ids": members})
        if exclude is None:
            return kept
        occupying = list(
            (
                await self.db.execute(
                    select(Booking.start_utc, Booking.end_utc).where(
                        Booking.org_id == self.scope.organization_id,
                        Booking.calendar_id == calendar.id,
                        Booking.status.in_(("confirmed", "rescheduled", "showed")),
                        Booking.id != exclude,
                    )
                )
            ).all()
        )
        filtered: list[dict] = []
        for slot in kept:
            slot_start = parse_instant(str(slot.get("start") or ""))
            slot_end = parse_instant(str(slot.get("end") or ""))
            if slot_start is None or slot_end is None:
                continue
            conflict = False
            for occ_start, occ_end in occupying:
                if occ_start < slot_end and occ_end > slot_start:
                    conflict = True
                    break
            if not conflict:
                filtered.append(slot)
        return filtered

    async def book(
        self,
        *,
        event_type_id: uuid.UUID,
        start: datetime,
        timezone_name: str,
        contact_id: uuid.UUID | None,
        contact_name: str | None,
        contact_email: str | None,
        contact_phone: str | None,
        member_user_id: uuid.UUID | None,
        form_data: dict | None,
        notify: bool,
    ) -> Booking:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        calendar = await require_calendar(
            self.db, self.scope.organization_id, event_type.calendar_id
        )
        contact: Contact | None = None
        if contact_id is not None:
            contact = (
                await self.db.execute(
                    select(Contact).where(
                        Contact.id == contact_id, Contact.org_id == self.scope.organization_id
                    )
                )
            ).scalar_one_or_none()
            if contact is None:
                raise NotFound("contact not found")
        elif contact_name or contact_email or contact_phone:
            contact = await _booking().resolve_or_create_contact(
                self.db,
                org_id=self.scope.organization_id,
                name=contact_name,
                email=contact_email,
                phone=contact_phone,
            )
            if contact is None:
                raise InvalidInput("an email or phone is required to create a new contact")
        try:
            return await _booking().create_booking(
                self.db,
                org_id=self.scope.organization_id,
                cal=calendar,
                event_type=event_type,
                contact=contact,
                start=aware(start),
                timezone_name=timezone_name,
                source="api",
                member_id=member_user_id,
                booked_by=self.scope.user_id,
                form_data=form_data,
                notify=notify,
                apply_resources=self._resources_flag(),
            )
        except ValueError as exc:
            raise Conflict(str(exc)) from exc

    async def list(
        self, *, from_: str | None, to: str | None, status_filter: str | None
    ) -> list[Booking]:
        statement = select(Booking).where(Booking.org_id == self.scope.organization_id)
        if from_:
            start = parse_instant(from_)
            if start is None:
                raise InvalidInput("from must be an ISO datetime")
            statement = statement.where(Booking.start_utc >= start)
        if to:
            end = parse_instant(to)
            if end is None:
                raise InvalidInput("to must be an ISO datetime")
            statement = statement.where(Booking.start_utc <= end)
        if status_filter and status_filter in BOOKING_STATUSES:
            statement = statement.where(Booking.status == status_filter)
        return list((await self.db.execute(statement.order_by(Booking.start_utc))).scalars().all())

    async def reschedule(
        self, booking_id: uuid.UUID, *, new_start: datetime, notify: bool
    ) -> Booking:
        booking = await self._visible_booking(booking_id)
        event_type = await require_event_type(
            self.db, self.scope.organization_id, booking.event_type_id
        )
        calendar = await require_calendar(self.db, self.scope.organization_id, booking.calendar_id)
        if not event_type.allow_reschedule:
            raise Forbidden("reschedule not allowed for this event type")
        contact = await contact_for_booking(self.db, booking)
        try:
            await _booking().reschedule_booking(
                self.db,
                booking=booking,
                cal=calendar,
                event_type=event_type,
                new_start=aware(new_start),
                contact=contact,
                notify=notify,
                presented_token=None,
            )
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        return booking

    async def cancel(self, booking_id: uuid.UUID, *, notify: bool) -> Booking:
        booking = await self._visible_booking(booking_id)
        contact = await contact_for_booking(self.db, booking)
        await _booking().cancel_booking(
            self.db, booking=booking, contact=contact, notify=notify, presented_token=None
        )
        return booking

    async def set_status(self, booking_id: uuid.UUID, status_value: str) -> Booking:
        status_value = (status_value or "").strip()
        if status_value not in SETTABLE_STATUSES:
            raise InvalidInput(f"status must be one of {SETTABLE_STATUSES}")
        booking = await self._visible_booking(booking_id)
        contact = await contact_for_booking(self.db, booking)
        await _booking().set_booking_status(
            self.db, booking=booking, status=status_value, contact=contact
        )
        return booking
