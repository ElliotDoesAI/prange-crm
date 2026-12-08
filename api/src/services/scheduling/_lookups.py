from __future__ import annotations
import re
import uuid
from datetime import date, datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact
from src.core.models.scheduling import Booking, Calendar, CalendarResource, EventType
from src.core.scope import Scope
from src.services._errors import BadRequest, InvalidInput, NotFound

UTC = timezone.utc
SLUG_RE = re.compile("^[a-z0-9][a-z0-9-]{0,118}[a-z0-9]$|^[a-z0-9]$")
MAX_RANGE_DAYS = 62


def slugify(name: str) -> str:
    slug = re.sub("[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug[:120] or uuid.uuid4().hex[:8]


def require_slug(slug: str) -> str:
    normalized = slug.lower()
    if not SLUG_RE.match(normalized):
        raise InvalidInput("invalid slug")
    return normalized


def parse_range(from_: str, to: str, *, max_days: int = MAX_RANGE_DAYS) -> tuple[date, date]:
    try:
        start = date.fromisoformat(from_[:10])
        end = date.fromisoformat(to[:10])
    except ValueError:
        raise BadRequest("from/to must be YYYY-MM-DD") from None
    if end < start:
        raise BadRequest("to must be >= from")
    if (end - start).days > max_days:
        raise BadRequest(f"range too wide (max {max_days} days)")
    return (start, end)


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def parse_instant(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError, OSError):
        return None


async def require_calendar(db: AsyncSession, org_id: uuid.UUID, calendar_id: uuid.UUID) -> Calendar:
    calendar = (
        await db.execute(
            select(Calendar).where(Calendar.id == calendar_id, Calendar.org_id == org_id)
        )
    ).scalar_one_or_none()
    if calendar is None:
        raise NotFound("calendar not found")
    return calendar


async def require_event_type(
    db: AsyncSession, org_id: uuid.UUID, event_type_id: uuid.UUID
) -> EventType:
    event_type = (
        await db.execute(
            select(EventType).where(EventType.id == event_type_id, EventType.org_id == org_id)
        )
    ).scalar_one_or_none()
    if event_type is None:
        raise NotFound("event type not found")
    return event_type


async def require_resource(
    db: AsyncSession, org_id: uuid.UUID, calendar_id: uuid.UUID, resource_id: uuid.UUID
) -> CalendarResource:
    resource = (
        await db.execute(
            select(CalendarResource).where(
                CalendarResource.id == resource_id,
                CalendarResource.calendar_id == calendar_id,
                CalendarResource.org_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if resource is None:
        raise NotFound("resource not found")
    return resource


async def require_booking(db: AsyncSession, org_id: uuid.UUID, booking_id: uuid.UUID) -> Booking:
    booking = (
        await db.execute(select(Booking).where(Booking.id == booking_id, Booking.org_id == org_id))
    ).scalar_one_or_none()
    if booking is None:
        raise NotFound("booking not found")
    return booking


async def contact_for_booking(db: AsyncSession, booking: Booking) -> Contact | None:
    if booking.contact_id is None:
        return None
    return (
        await db.execute(
            select(Contact).where(
                Contact.id == booking.contact_id, Contact.org_id == booking.org_id
            )
        )
    ).scalar_one_or_none()


async def tenant_for_org(db: AsyncSession, org_id: uuid.UUID):
    from src.core.models.crm import Tenant

    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        raise NotFound("unknown org")
    return tenant


def org_id_of(scope: Scope) -> uuid.UUID:
    return scope.organization_id
