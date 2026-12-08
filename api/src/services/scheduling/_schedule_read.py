from __future__ import annotations
import uuid
from dataclasses import dataclass
from urllib.parse import urlparse
from sqlalchemy import select
from src.core.models.activity import Activity
from src.core.models.crm import Contact
from src.core.models.organization import OrgMember
from src.core.models.scheduling import Booking, Calendar, EventType
from src.core.scope import Scope
from src.services._errors import InvalidInput
from src.services.scheduling._lookups import parse_instant

_SAFE_JOIN_SCHEMES = frozenset({"http", "https"})
_LOCATION_LABELS = {
    "google_meet": "Google Meet",
    "zoom": "Zoom",
    "ms_teams": "Microsoft Teams",
    "phone": "Phone call",
    "in_person": "In person",
    "custom": "Custom / link",
    "ask": "Ask the booker",
}


def safe_join_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > 2000:
        return None
    if any((ord(ch) < 32 or ord(ch) == 127 for ch in text)):
        return None
    lowered = text.lower()
    if lowered.startswith(("javascript:", "data:", "vbscript:")):
        return None
    try:
        parsed = urlparse(text)
        if not parsed.hostname or "\\" in text or any((ch.isspace() for ch in text)):
            return None
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() not in _SAFE_JOIN_SCHEMES or not parsed.netloc:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if "@" in (parsed.netloc or ""):
        return None
    return text


def _iso(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (ValueError, OverflowError, OSError):
            return None
    return parse_instant(str(value)).isoformat() if parse_instant(str(value)) else None


def location_detail(config: object) -> str | None:
    if not isinstance(config, dict):
        return None
    kind = config.get("type") or config.get("kind")
    for key in ("location", "address", "phone", "url", "custom_url", "customUrl"):
        raw = config.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        text = raw.strip()
        looks_like_url = text.lower().startswith(
            ("http://", "https://", "javascript:", "data:", "vbscript:")
        )
        if key in {"url", "custom_url", "customUrl"} or looks_like_url:
            return safe_join_url(text) or None
        return text
    if isinstance(kind, str) and kind.strip():
        return _LOCATION_LABELS.get(kind.strip())
    return None


def _require_query_bound(raw: str | None, *, name: str):
    if raw is None:
        return None
    parsed = parse_instant(raw)
    if parsed is None:
        raise InvalidInput(f"{name} must be an ISO datetime")
    return parsed


@dataclass
class AppointmentRow:
    id: uuid.UUID
    title: str
    start: str | None
    end: str | None
    status: str | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    booking_id: uuid.UUID | None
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


def _in_range(start: object, start_bound, end_bound) -> bool:
    if hasattr(start, "tzinfo"):
        instant = start
        if getattr(instant, "tzinfo", None) is None:
            instant = parse_instant(instant.isoformat()) if hasattr(instant, "isoformat") else None
        elif start_bound is not None or end_bound is not None:
            try:
                from datetime import timezone

                instant = instant.astimezone(timezone.utc)
            except (ValueError, OverflowError, OSError):
                return False
    else:
        instant = parse_instant(str(start) if start else None)
    if instant is None:
        return start_bound is None and end_bound is None
    if start_bound is not None and instant < start_bound:
        return False
    if end_bound is not None and instant > end_bound:
        return False
    return True


def _visible_contact(
    scope: Scope, contact: Contact | None, contact_id: uuid.UUID | None
) -> tuple[uuid.UUID | None, str | None, bool]:
    if contact_id is None:
        return (None, None, True)
    if contact is None or contact.org_id != scope.organization_id:
        return (None, None, not scope.viewer.restricts_assigned_data)
    if not scope.can_see(contact.assigned_to):
        return (None, None, False)
    return (contact.id, contact.full_name, True)


def _as_uuid(raw: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError, AttributeError):
        return None


async def list_appointments(
    scope: Scope, *, from_: str | None, to: str | None
) -> list[AppointmentRow]:
    start_bound = _require_query_bound(from_, name="from")
    end_bound = _require_query_bound(to, name="to")
    if start_bound is not None and end_bound is not None and (end_bound < start_bound):
        raise InvalidInput("to must be >= from")
    bookings = list(
        (await scope.db.execute(select(Booking).where(Booking.org_id == scope.organization_id)))
        .scalars()
        .all()
    )
    native_ids = {row.id for row in bookings}
    activities = list(
        (
            await scope.db.execute(
                select(Activity)
                .where(Activity.org_id == scope.organization_id, Activity.kind == "appointment")
                .order_by(Activity.created_at, Activity.id)
            )
        )
        .scalars()
        .all()
    )
    latest_history: dict[str, Activity] = {}
    for activity in activities:
        meta = activity.meta if isinstance(activity.meta, dict) else {}
        uid = meta.get("uid")
        uid_uuid = _as_uuid(uid)
        if meta.get("source") == "native" and uid_uuid in native_ids:
            continue
        key = f"uid:{uid}" if uid else f"act:{activity.id}"
        latest_history[key] = activity
    calendar_ids = {row.calendar_id for row in bookings if row.calendar_id}
    event_type_ids = {row.event_type_id for row in bookings if row.event_type_id}
    contact_ids = {row.contact_id for row in bookings if row.contact_id}
    host_ids = {row.assigned_member_user_id for row in bookings if row.assigned_member_user_id}
    for booking in bookings:
        meta = booking.meta if isinstance(booking.meta, dict) else {}
        booker_id = _as_uuid(meta.get("booked_by"))
        if booker_id:
            host_ids.add(booker_id)
    for activity in latest_history.values():
        if activity.contact_id:
            contact_ids.add(activity.contact_id)
        meta = activity.meta if isinstance(activity.meta, dict) else {}
        cal_id = _as_uuid(meta.get("calendar_id"))
        et_id = _as_uuid(meta.get("event_type_id"))
        if cal_id:
            calendar_ids.add(cal_id)
        if et_id:
            event_type_ids.add(et_id)
    calendars = {}
    if calendar_ids:
        calendars = {
            row.id: row
            for row in (
                await scope.db.execute(
                    select(Calendar).where(
                        Calendar.org_id == scope.organization_id, Calendar.id.in_(calendar_ids)
                    )
                )
            )
            .scalars()
            .all()
        }
    event_types = {}
    if event_type_ids:
        event_types = {
            row.id: row
            for row in (
                await scope.db.execute(
                    select(EventType).where(
                        EventType.org_id == scope.organization_id, EventType.id.in_(event_type_ids)
                    )
                )
            )
            .scalars()
            .all()
        }
    contacts = {}
    if contact_ids:
        contacts = {
            row.id: row
            for row in (
                await scope.db.execute(
                    select(Contact).where(
                        Contact.org_id == scope.organization_id, Contact.id.in_(contact_ids)
                    )
                )
            )
            .scalars()
            .all()
        }
    host_names: dict[uuid.UUID, str] = {}
    member_ids: set[uuid.UUID] = set()
    if host_ids:
        members = list(
            (
                await scope.db.execute(
                    select(OrgMember).where(
                        OrgMember.org_id == scope.organization_id, OrgMember.user_id.in_(host_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        member_ids = {m.user_id for m in members}
        if member_ids:
            from src.services.administration._staff import emails_for

            emails: dict[uuid.UUID, str] = {}
            try:
                async with scope.db.begin_nested():
                    emails = await emails_for(scope.db, list(member_ids))
            except Exception:
                emails = {}
            for member_id in member_ids:
                email = emails.get(member_id)
                if email:
                    host_names[member_id] = email
    items: list[AppointmentRow] = []
    from src.services.booking import booking_sync_warnings as _warnings_for

    for booking in bookings:
        if not _in_range(booking.start_utc, start_bound, end_bound):
            continue
        contact = contacts.get(booking.contact_id) if booking.contact_id else None
        contact_id, contact_name, visible = _visible_contact(scope, contact, booking.contact_id)
        if not visible:
            continue
        calendar = calendars.get(booking.calendar_id)
        event_type = event_types.get(booking.event_type_id)
        meta = booking.meta if isinstance(booking.meta, dict) else {}
        row_id = booking.activity_id or booking.id
        host_id = booking.assigned_member_user_id
        host_id = host_id if host_id in member_ids else None
        booker_id = _as_uuid(meta.get("booked_by"))
        booker_id = booker_id if booker_id in member_ids else None
        items.append(
            AppointmentRow(
                id=row_id,
                title=booking.title or "Appointment",
                start=_iso(booking.start_utc),
                end=_iso(booking.end_utc),
                status=booking.status,
                contact_id=contact_id,
                contact_name=contact_name,
                booking_id=booking.id,
                calendar_id=calendar.id if calendar else None,
                calendar_name=calendar.name if calendar else None,
                event_type_id=event_type.id if event_type else None,
                event_type_name=event_type.name if event_type else None,
                assigned_member_user_id=host_id,
                assigned_host_name=host_names.get(host_id) if host_id else None,
                booked_by=str(booker_id) if booker_id else None,
                booked_by_name=(
                    meta.get("booked_by_name")
                    if isinstance(meta.get("booked_by_name"), str)
                    else host_names.get(booker_id)
                )
                if booker_id
                else None,
                timezone=booking.timezone,
                location=location_detail(event_type.location_config if event_type else None),
                join_url=safe_join_url(meta.get("meet_link")),
                source="native",
                view_only=False,
                google_sync_warning=_warnings_for(booking) or None,
            )
        )
    for activity in latest_history.values():
        meta = activity.meta if isinstance(activity.meta, dict) else {}
        if not _in_range(meta.get("start"), start_bound, end_bound):
            continue
        contact = contacts.get(activity.contact_id) if activity.contact_id else None
        contact_id, contact_name, visible = _visible_contact(scope, contact, activity.contact_id)
        if not visible:
            continue
        attendee = meta.get("attendee_name")
        if contact_name is None and isinstance(attendee, str) and attendee.strip():
            if activity.contact_id is None:
                contact_name = attendee.strip()
        calendar = calendars.get(_as_uuid(meta.get("calendar_id")))
        event_type = event_types.get(_as_uuid(meta.get("event_type_id")))
        source = "imported"
        if meta.get("source") == "native":
            source = "native"
        items.append(
            AppointmentRow(
                id=activity.id,
                title=activity.body or "Appointment",
                start=_iso(meta.get("start")),
                end=_iso(meta.get("end")),
                status=str(meta.get("status")) if meta.get("status") else None,
                contact_id=contact_id,
                contact_name=contact_name,
                booking_id=None,
                calendar_id=calendar.id if calendar else None,
                calendar_name=calendar.name if calendar else None,
                event_type_id=event_type.id if event_type else None,
                event_type_name=event_type.name if event_type else None,
                assigned_member_user_id=None,
                assigned_host_name=None,
                booked_by=None,
                booked_by_name=None,
                timezone=str(meta.get("tz")) if meta.get("tz") else None,
                location=location_detail(meta.get("location_config")),
                join_url=safe_join_url(meta.get("meet_link") or meta.get("join_url")),
                source=source,
                view_only=True,
                google_sync_warning=None,
            )
        )
    items.sort(key=lambda row: row.start or "")
    return items
