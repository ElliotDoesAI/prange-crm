from __future__ import annotations
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db, get_db_public
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.scheduling import Calendar, EventType
from src.routes._http import bind_scope, http_errors
from src.services.booking import booking_sync_warnings as _booking_sync_warnings
from src.services.scheduling import bookings as booking_app
from src.services.scheduling import catalog as catalog_app
from src.services.scheduling import public as public_app

router = APIRouter(prefix="/scheduling", tags=["scheduling"])
public_router = APIRouter(prefix="/public/scheduling", tags=["scheduling-public"])
UTC = timezone.utc


class CalendarCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    slug: str | None = Field(default=None, max_length=120)
    calendar_type: str = "round_robin"
    rr_strategy: str = "availability"
    auto_confirm: bool = True
    widget_config: dict | None = None
    confirmation_config: dict | None = None


class CalendarUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    calendar_type: str | None = None
    rr_strategy: str | None = None
    auto_confirm: bool | None = None
    is_active: bool | None = None
    widget_config: dict | None = None
    confirmation_config: dict | None = None


class CalendarOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    slug: str
    calendar_type: str
    rr_strategy: str
    auto_confirm: bool
    is_active: bool
    widget_config: dict | None
    confirmation_config: dict | None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class EventTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = None
    duration_min: int = Field(default=30, ge=1, le=1440)
    slot_interval_min: int = Field(default=30, ge=1, le=1440)
    pre_buffer_min: int = Field(default=0, ge=0, le=1440)
    post_buffer_min: int = Field(default=0, ge=0, le=1440)
    min_notice_min: int = Field(default=0, ge=0)
    booking_range_days: int = Field(default=30, ge=1, le=365)
    per_slot_cap: int = Field(default=1, ge=1, le=1000)
    per_day_cap: int | None = Field(default=None, ge=1)
    location_config: dict | None = None
    form_fields: list | None = None
    allow_reschedule: bool = True
    allow_cancel: bool = True


class EventTypeUpdate(BaseModel):
    name: str | None = None
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = None
    duration_min: int | None = Field(default=None, ge=1, le=1440)
    slot_interval_min: int | None = Field(default=None, ge=1, le=1440)
    pre_buffer_min: int | None = Field(default=None, ge=0, le=1440)
    post_buffer_min: int | None = Field(default=None, ge=0, le=1440)
    min_notice_min: int | None = Field(default=None, ge=0)
    booking_range_days: int | None = Field(default=None, ge=1, le=365)
    per_slot_cap: int | None = Field(default=None, ge=1, le=1000)
    per_day_cap: int | None = Field(default=None, ge=1)
    location_config: dict | None = None
    form_fields: list | None = None
    allow_reschedule: bool | None = None
    allow_cancel: bool | None = None
    is_active: bool | None = None


class EventTypeOut(BaseModel):
    id: uuid.UUID
    calendar_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    duration_min: int
    slot_interval_min: int
    pre_buffer_min: int
    post_buffer_min: int
    min_notice_min: int
    booking_range_days: int
    per_slot_cap: int
    per_day_cap: int | None
    location_config: dict | None
    form_fields: list | None
    allow_reschedule: bool
    allow_cancel: bool
    is_active: bool


class MemberIn(BaseModel):
    member_user_id: uuid.UUID
    priority: float = 0.5
    is_primary: bool = False
    timezone: str = "UTC"


class MemberSyncIn(BaseModel):
    enabled: bool
    google_calendar_id: str = Field(default="primary", max_length=320)


class ResourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    key: str | None = Field(default=None, max_length=120)
    description: str | None = None
    quantity: int = Field(default=1, ge=1, le=10000)
    is_active: bool = True
    meta: dict | None = None


class ResourceUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    quantity: int | None = Field(default=None, ge=1, le=10000)
    is_active: bool | None = None
    meta: dict | None = None


class ResourceOut(BaseModel):
    id: uuid.UUID
    calendar_id: uuid.UUID
    key: str
    name: str
    description: str | None
    quantity: int
    is_active: bool
    meta: dict | None


class EventTypeResourceIn(BaseModel):
    calendar_resource_id: uuid.UUID
    quantity_required: int = Field(default=1, ge=1, le=10000)


class WeeklyWindow(BaseModel):
    weekday: int = Field(ge=0, le=6)
    open_minute: int = Field(ge=0, le=1440)
    close_minute: int = Field(ge=0, le=1440)


class AvailabilityIn(BaseModel):
    member_user_id: uuid.UUID | None = None
    timezone: str = "UTC"
    weekly: list[WeeklyWindow] = Field(default_factory=list)
    overrides: list[dict] = Field(default_factory=list)


class BookIn(BaseModel):
    event_type_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    start: datetime
    timezone: str = "UTC"
    member_user_id: uuid.UUID | None = None
    form_data: dict | None = None
    notify: bool = True
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None


class RescheduleIn(BaseModel):
    new_start: datetime
    notify: bool = True


class CancelIn(BaseModel):
    notify: bool = True


class StatusIn(BaseModel):
    status: str


class ChannelMessage(BaseModel):
    text: str = ""
    sms: bool = True
    email: bool = False


class ReminderMessage(ChannelMessage):
    offset_minutes: int = 30


class NoShowMessage(ChannelMessage):
    delay_minutes: int = 60


class BookingMessagesBody(BaseModel):
    confirmation: ChannelMessage | None = None
    reminders: list[ReminderMessage] | None = None
    no_show_followups: list[NoShowMessage] | None = None


class PublicBookIn(BaseModel):
    sms_consent: StrictBool = False
    sms_consent_text: str | None = Field(default=None, max_length=1000)
    event_type_slug: str
    start: datetime
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    timezone: str = "UTC"
    form_data: dict | None = None


class PublicRescheduleIn(BaseModel):
    new_start: datetime


def _calendar_out(calendar: Calendar) -> CalendarOut:
    return CalendarOut(
        id=calendar.id,
        name=calendar.name,
        description=calendar.description,
        slug=calendar.slug,
        calendar_type=calendar.calendar_type,
        rr_strategy=calendar.rr_strategy,
        auto_confirm=calendar.auto_confirm,
        is_active=calendar.is_active,
        widget_config=calendar.widget_config,
        confirmation_config=calendar.confirmation_config,
        created_at=calendar.created_at,
        updated_at=calendar.updated_at,
    )


def _event_type_out(event_type: EventType) -> EventTypeOut:
    return EventTypeOut(
        id=event_type.id,
        calendar_id=event_type.calendar_id,
        name=event_type.name,
        slug=event_type.slug,
        description=event_type.description,
        duration_min=event_type.duration_min,
        slot_interval_min=event_type.slot_interval_min,
        pre_buffer_min=event_type.pre_buffer_min,
        post_buffer_min=event_type.post_buffer_min,
        min_notice_min=event_type.min_notice_min,
        booking_range_days=event_type.booking_range_days,
        per_slot_cap=event_type.per_slot_cap,
        per_day_cap=event_type.per_day_cap,
        location_config=event_type.location_config,
        form_fields=event_type.form_fields,
        allow_reschedule=event_type.allow_reschedule,
        allow_cancel=event_type.allow_cancel,
        is_active=event_type.is_active,
    )


def _resource_out(resource) -> ResourceOut:
    return ResourceOut(
        id=resource.id,
        calendar_id=resource.calendar_id,
        key=resource.key,
        name=resource.name,
        description=resource.description,
        quantity=resource.quantity,
        is_active=resource.is_active,
        meta=resource.meta,
    )


def _booking_out(booking) -> dict:
    return {
        "id": str(booking.id),
        "calendar_id": str(booking.calendar_id),
        "event_type_id": str(booking.event_type_id),
        "contact_id": str(booking.contact_id) if booking.contact_id else None,
        "assigned_member_user_id": str(booking.assigned_member_user_id)
        if booking.assigned_member_user_id
        else None,
        "title": booking.title,
        "start": booking.start_utc.astimezone(UTC).isoformat(),
        "end": booking.end_utc.astimezone(UTC).isoformat(),
        "timezone": booking.timezone,
        "status": booking.status,
        "source": booking.source,
        "reschedule_token": booking.reschedule_token,
        "cancel_token": booking.cancel_token,
        "booked_by": (booking.meta or {}).get("booked_by"),
        "booked_by_name": (booking.meta or {}).get("booked_by_name"),
        "google_sync_warning": _booking_sync_warnings(booking) or None,
    }


@router.get("/booking-messages")
async def get_booking_messages_route(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await catalog_app(bind_scope(db, org)).booking_messages()


@router.put("/booking-messages")
async def put_booking_messages_route(
    body: BookingMessagesBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        current = await catalog_app(bind_scope(db, org)).booking_messages()
        raw = {
            "confirmation": body.confirmation.model_dump()
            if body.confirmation is not None
            else current["confirmation"],
            "reminders": [item.model_dump() for item in body.reminders]
            if body.reminders is not None
            else current["reminders"],
            "no_show_followups": [item.model_dump() for item in body.no_show_followups]
            if body.no_show_followups is not None
            else current["no_show_followups"],
        }
        return await catalog_app(bind_scope(db, org)).save_booking_messages(raw)


@router.get("/calendars")
async def list_calendars(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_calendars()
    return {"items": [_calendar_out(row).model_dump() for row in rows]}


@router.post("/calendars", status_code=201)
async def create_calendar(
    body: CalendarCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        calendar = await catalog_app(bind_scope(db, org)).create_calendar(
            name=body.name,
            description=body.description,
            slug=body.slug,
            calendar_type=body.calendar_type,
            rr_strategy=body.rr_strategy,
            auto_confirm=body.auto_confirm,
            widget_config=body.widget_config,
            confirmation_config=body.confirmation_config,
        )
    return _calendar_out(calendar).model_dump()


@router.patch("/calendars/{calendar_id}")
async def update_calendar(
    calendar_id: uuid.UUID,
    body: CalendarUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        calendar = await catalog_app(bind_scope(db, org)).update_calendar(
            calendar_id, body.model_dump(exclude_unset=True)
        )
    return _calendar_out(calendar).model_dump()


@router.delete("/calendars/{calendar_id}", status_code=204)
async def delete_calendar(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await catalog_app(bind_scope(db, org)).delete_calendar(calendar_id)


@router.get("/calendars/{calendar_id}/members")
async def list_members(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_members(calendar_id)
    return {
        "items": [
            {
                "id": str(member.id),
                "member_user_id": str(member.member_user_id),
                "priority": float(member.priority),
                "is_primary": member.is_primary,
                "timezone": member.timezone,
                "sync_enabled": bool((member.sync_config or {}).get("enabled")),
                "google_calendar_id": (member.sync_config or {}).get("google_calendar_id")
                or "primary",
            }
            for member in rows
        ]
    }


@router.put("/calendars/{calendar_id}/members")
async def set_members(
    calendar_id: uuid.UUID,
    members: list[MemberIn],
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        count = await catalog_app(bind_scope(db, org)).set_members(
            calendar_id, [member.model_dump() for member in members]
        )
    return {"ok": True, "count": count}


@router.get("/calendars/{calendar_id}/sync-status")
async def calendar_sync_status(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await catalog_app(bind_scope(db, org)).sync_status(calendar_id)


@router.put("/calendars/{calendar_id}/members/{member_user_id}/sync")
async def set_member_sync(
    calendar_id: uuid.UUID,
    member_user_id: uuid.UUID,
    body: MemberSyncIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await catalog_app(bind_scope(db, org)).set_member_sync(
            calendar_id,
            member_user_id,
            enabled=body.enabled,
            google_calendar_id=body.google_calendar_id,
        )


@router.get("/calendars/{calendar_id}/event-types")
async def list_event_types(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_event_types(calendar_id)
    return {"items": [_event_type_out(row).model_dump() for row in rows]}


@router.post("/calendars/{calendar_id}/event-types", status_code=201)
async def create_event_type(
    calendar_id: uuid.UUID,
    body: EventTypeCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        event_type = await catalog_app(bind_scope(db, org)).create_event_type(
            calendar_id, body.model_dump()
        )
    return _event_type_out(event_type).model_dump()


@router.patch("/event-types/{event_type_id}")
async def update_event_type(
    event_type_id: uuid.UUID,
    body: EventTypeUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        event_type = await catalog_app(bind_scope(db, org)).update_event_type(
            event_type_id, body.model_dump(exclude_unset=True)
        )
    return _event_type_out(event_type).model_dump()


@router.delete("/event-types/{event_type_id}", status_code=204)
async def delete_event_type(
    event_type_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await catalog_app(bind_scope(db, org)).delete_event_type(event_type_id)


@router.get("/calendars/{calendar_id}/resources")
async def list_resources(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_resources(calendar_id)
    return {"items": [_resource_out(row).model_dump() for row in rows]}


@router.post("/calendars/{calendar_id}/resources", status_code=201)
async def create_resource(
    calendar_id: uuid.UUID,
    body: ResourceCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        resource = await catalog_app(bind_scope(db, org)).create_resource(
            calendar_id, body.model_dump()
        )
    return _resource_out(resource).model_dump()


@router.patch("/calendars/{calendar_id}/resources/{resource_id}")
async def update_resource(
    calendar_id: uuid.UUID,
    resource_id: uuid.UUID,
    body: ResourceUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        resource = await catalog_app(bind_scope(db, org)).update_resource(
            calendar_id, resource_id, body.model_dump(exclude_unset=True)
        )
    return _resource_out(resource).model_dump()


@router.delete("/calendars/{calendar_id}/resources/{resource_id}", status_code=204)
async def delete_resource(
    calendar_id: uuid.UUID,
    resource_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await catalog_app(bind_scope(db, org)).delete_resource(calendar_id, resource_id)


@router.get("/event-types/{event_type_id}/resources")
async def list_event_type_resources(
    event_type_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_event_type_resources(event_type_id)
    return {
        "items": [
            {
                "calendar_resource_id": str(row.calendar_resource_id),
                "quantity_required": row.quantity_required,
            }
            for row in rows
        ]
    }


@router.put("/event-types/{event_type_id}/resources")
async def set_event_type_resources(
    event_type_id: uuid.UUID,
    links: list[EventTypeResourceIn],
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        count = await catalog_app(bind_scope(db, org)).set_event_type_resources(
            event_type_id, [link.model_dump() for link in links]
        )
    return {"ok": True, "count": count}


@router.get("/calendars/{calendar_id}/availability")
async def get_availability(
    calendar_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await catalog_app(bind_scope(db, org)).list_availability(calendar_id)
    return {
        "items": [
            {
                "id": str(row.id),
                "member_user_id": str(row.member_user_id) if row.member_user_id else None,
                "timezone": row.timezone,
                "weekly": row.weekly,
                "overrides": row.overrides,
            }
            for row in rows
        ]
    }


@router.put("/calendars/{calendar_id}/availability")
async def set_availability(
    calendar_id: uuid.UUID,
    body: AvailabilityIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        schedule_id = await catalog_app(bind_scope(db, org)).set_availability(
            calendar_id,
            member_user_id=body.member_user_id,
            timezone=body.timezone,
            weekly=[window.model_dump() for window in body.weekly],
            overrides=body.overrides,
        )
    return {"ok": True, "id": str(schedule_id)}


@router.get("/event-types/{event_type_id}/slots")
async def get_slots(
    event_type_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    from_: str = Query(alias="from"),
    to: str = Query(...),
    exclude_booking_id: uuid.UUID | None = Query(default=None),
) -> dict:
    with http_errors():
        slots = await booking_app(bind_scope(db, org)).slots(
            event_type_id, from_, to, exclude_booking_id=exclude_booking_id
        )
    return {"slots": slots}


@router.post("/book", status_code=201)
async def book(
    body: BookIn, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        booking = await booking_app(bind_scope(db, org)).book(
            event_type_id=body.event_type_id,
            start=body.start,
            timezone_name=body.timezone,
            contact_id=body.contact_id,
            contact_name=body.contact_name,
            contact_email=body.contact_email,
            contact_phone=body.contact_phone,
            member_user_id=body.member_user_id,
            form_data=body.form_data,
            notify=body.notify,
        )
    return _booking_out(booking)


@router.get("/bookings")
async def list_bookings(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> dict:
    with http_errors():
        rows = await booking_app(bind_scope(db, org)).list(
            from_=from_, to=to, status_filter=status_filter
        )
    return {"items": [_booking_out(row) for row in rows]}


@router.post("/bookings/{booking_id}/reschedule")
async def reschedule(
    booking_id: uuid.UUID,
    body: RescheduleIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        booking = await booking_app(bind_scope(db, org)).reschedule(
            booking_id, new_start=body.new_start, notify=body.notify
        )
    return _booking_out(booking)


@router.post("/bookings/{booking_id}/cancel")
async def cancel(
    booking_id: uuid.UUID,
    body: CancelIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        booking = await booking_app(bind_scope(db, org)).cancel(booking_id, notify=body.notify)
    return _booking_out(booking)


@router.post("/bookings/{booking_id}/status")
async def set_status(
    booking_id: uuid.UUID,
    body: StatusIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        booking = await booking_app(bind_scope(db, org)).set_status(booking_id, body.status)
    return _booking_out(booking)


@public_router.get("/manage/{token}")
async def public_manage_info(token: str, db: AsyncSession = Depends(get_db_public)) -> dict:
    with http_errors():
        return await public_app(db).manage_info(token)


@public_router.post("/reschedule/{token}")
async def public_reschedule(
    token: str, body: PublicRescheduleIn, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await public_app(db).reschedule(token, body.new_start)


@public_router.post("/cancel/{token}")
async def public_cancel(token: str, db: AsyncSession = Depends(get_db_public)) -> dict:
    with http_errors():
        return await public_app(db).cancel(token)


@public_router.get("/{calendar_slug}")
async def public_calendar_info(
    calendar_slug: str, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await public_app(db).calendar_info(calendar_slug)


@public_router.get("/{calendar_slug}/{event_slug}")
async def public_event_info(
    calendar_slug: str, event_slug: str, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await public_app(db).event_info(calendar_slug, event_slug)


@public_router.get("/{calendar_slug}/{event_slug}/slots")
async def public_slots(
    calendar_slug: str,
    event_slug: str,
    db: AsyncSession = Depends(get_db_public),
    from_: str = Query(alias="from"),
    to: str = Query(...),
) -> dict:
    with http_errors():
        return {"slots": await public_app(db).slots(calendar_slug, event_slug, from_, to)}


@public_router.post("/{calendar_slug}/{event_slug}/book", status_code=201)
async def public_book(
    calendar_slug: str,
    event_slug: str,
    body: PublicBookIn,
    db: AsyncSession = Depends(get_db_public),
) -> dict:
    with http_errors():
        return await public_app(db).book(
            calendar_slug,
            event_slug,
            sms_consent=body.sms_consent,
            sms_consent_text=body.sms_consent_text,
            start=body.start,
            name=body.name,
            email=body.email,
            phone=body.phone,
            timezone_name=body.timezone,
            form_data=body.form_data,
        )


from src.core.permissions import enforce_module

enforce_module(router, "calendar")
