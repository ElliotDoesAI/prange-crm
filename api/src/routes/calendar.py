from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.routes._http import bind_scope, http_errors
from src.services.scheduling import (
    calcom_book,
    calcom_slots,
    ingest_calcom_webhook,
    list_appointments,
)

router = APIRouter(tags=["calendar"])
webhooks_bridge_router = APIRouter(tags=["calendar"])


@webhooks_bridge_router.post("/webhooks/calcom")
async def calcom_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_cal_signature_256: str | None = Header(default=None),
) -> dict:
    raw = await request.body()
    body = await request.json()
    with http_errors():
        return await ingest_calcom_webhook(db, raw=raw, signature=x_cal_signature_256, body=body)


class SlotsOut(BaseModel):
    slots: dict[str, list[str]]


@router.get("/calendar/slots", response_model=SlotsOut)
async def calendar_slots(
    org: OrgContext = Depends(get_current_org),
    event_type: str = Query(default="30min"),
    from_: str = Query(alias="from"),
    to: str = Query(...),
    timezone: str = Query(default="UTC"),
) -> SlotsOut:
    with http_errors():
        slots = await calcom_slots(event_type=event_type, from_=from_, to=to, timezone=timezone)
    return SlotsOut(slots=slots)


class BookBody(BaseModel):
    contact_id: uuid.UUID
    start: str
    event_type: str = "30min"
    notes: str = ""
    timezone: str = "UTC"


@router.post("/calendar/book")
async def calendar_book(
    body: BookBody, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await calcom_book(
            bind_scope(db, org),
            contact_id=body.contact_id,
            start=body.start,
            event_type=body.event_type,
            notes=body.notes,
            timezone_name=body.timezone,
        )


class AppointmentOut(BaseModel):
    id: uuid.UUID
    title: str
    start: str | None
    end: str | None
    status: str | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    booking_id: uuid.UUID | None = None
    calendar_id: uuid.UUID | None = None
    calendar_name: str | None = None
    event_type_id: uuid.UUID | None = None
    event_type_name: str | None = None
    assigned_member_user_id: uuid.UUID | None = None
    assigned_host_name: str | None = None
    booked_by: str | None = None
    booked_by_name: str | None = None
    timezone: str | None = None
    location: str | None = None
    join_url: str | None = None
    source: str | None = None
    view_only: bool = False
    google_sync_warning: list[dict] | None = None


class AppointmentList(BaseModel):
    items: list[AppointmentOut]


@router.get("/calendar/appointments", response_model=AppointmentList)
async def list_appointments_route(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = Query(default=None),
) -> AppointmentList:
    with http_errors():
        rows = await list_appointments(bind_scope(db, org), from_=from_, to=to)
    return AppointmentList(
        items=[
            AppointmentOut(
                id=row.id,
                title=row.title,
                start=row.start,
                end=row.end,
                status=row.status,
                contact_id=row.contact_id,
                contact_name=row.contact_name,
                booking_id=row.booking_id,
                calendar_id=row.calendar_id,
                calendar_name=row.calendar_name,
                event_type_id=row.event_type_id,
                event_type_name=row.event_type_name,
                assigned_member_user_id=row.assigned_member_user_id,
                assigned_host_name=row.assigned_host_name,
                booked_by=row.booked_by,
                booked_by_name=row.booked_by_name,
                timezone=row.timezone,
                location=row.location,
                join_url=row.join_url,
                source=row.source,
                view_only=row.view_only,
                google_sync_warning=row.google_sync_warning,
            )
            for row in rows
        ]
    )


from src.core.permissions import enforce_module

enforce_module(router, "calendar")
