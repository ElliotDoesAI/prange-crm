from __future__ import annotations
import uuid
from hmac import compare_digest
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.routes._http import http_errors
from src.services.scheduling import internal as internal_app

router = APIRouter(prefix="/internal/scheduling", tags=["internal-scheduling"])


def _check_secret(provided: str | None) -> None:
    expected = settings.telephony_shared_secret or ""
    if not expected or not compare_digest((provided or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="bad shared secret")


class SlotsIn(BaseModel):
    org_id: uuid.UUID
    event_type_slug: str | None = None
    event_type_id: str | None = None
    from_iso: str | None = None
    to_iso: str | None = None
    timezone: str = "UTC"


class BookIn(BaseModel):
    org_id: uuid.UUID
    start_iso: str
    event_type_slug: str | None = None
    event_type_id: str | None = None
    contact_id: str | None = None
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    intent: str | None = None
    timezone: str = "UTC"
    notify: bool = True


class RescheduleIn(BaseModel):
    org_id: uuid.UUID
    new_start_iso: str
    booking_id: str | None = None
    contact_id: str | None = None
    phone: str | None = None
    timezone: str = "UTC"
    notify: bool = True


class CancelIn(BaseModel):
    org_id: uuid.UUID
    booking_id: str | None = None
    contact_id: str | None = None
    phone: str | None = None
    reason: str | None = None
    notify: bool = True


@router.post("/slots")
async def internal_slots(
    body: SlotsIn,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await internal_app(db).slots(
            org_id=body.org_id,
            event_type_slug=body.event_type_slug,
            event_type_id=body.event_type_id,
            from_iso=body.from_iso,
            to_iso=body.to_iso,
        )


@router.post("/book")
async def internal_book(
    body: BookIn,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await internal_app(db).book(
            org_id=body.org_id,
            start_iso=body.start_iso,
            event_type_slug=body.event_type_slug,
            event_type_id=body.event_type_id,
            contact_id=body.contact_id,
            name=body.name,
            email=body.email,
            phone=body.phone,
            intent=body.intent,
            timezone_name=body.timezone,
            notify=body.notify,
        )


@router.post("/reschedule")
async def internal_reschedule(
    body: RescheduleIn,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await internal_app(db).reschedule(
            org_id=body.org_id,
            new_start_iso=body.new_start_iso,
            booking_id=body.booking_id,
            contact_id=body.contact_id,
            phone=body.phone,
            notify=body.notify,
        )


@router.post("/cancel")
async def internal_cancel(
    body: CancelIn,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await internal_app(db).cancel(
            org_id=body.org_id,
            booking_id=body.booking_id,
            contact_id=body.contact_id,
            phone=body.phone,
            notify=body.notify,
        )
