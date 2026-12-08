from __future__ import annotations
from hmac import compare_digest
from src.core.config import settings as product_settings
import logging
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.crm import Contact, Tenant
from src.core.models.scheduling import (
    AvailabilitySchedule,
    Booking,
    Calendar,
    CalendarMember,
    CalendarResource,
    EventType,
    EventTypeResource,
    ResourceBooking,
)
from src.services import calendar_connections as cc
from src.services import calendar_sync_health as sync_health
from src.services._errors import NotFound
from src.services.automation_actions import cancel_scheduled_by_key
from src.services.automations import emit_event
from src.services.email_accounts import canonical_org_account, fresh_access_token
from src.services.scheduling._slot_engine import (
    DateOverride,
    EventTypeSpec,
    MemberAvailability,
    ResourceAvailability,
    Window,
    compute_slots,
    select_round_robin,
)
from src.services.timeline import record
from src.services.timezone import org_display_tz

logger = logging.getLogger(__name__)
UTC = timezone.utc


def _spec_from_event_type(et: EventType, cal: Calendar) -> EventTypeSpec:
    return EventTypeSpec(
        duration_min=et.duration_min,
        slot_interval_min=et.slot_interval_min,
        pre_buffer_min=et.pre_buffer_min,
        post_buffer_min=et.post_buffer_min,
        min_notice_min=et.min_notice_min,
        booking_range_days=et.booking_range_days,
        per_slot_cap=et.per_slot_cap,
        per_day_cap=et.per_day_cap,
        calendar_type=cal.calendar_type,
        rr_strategy=cal.rr_strategy,
    )


def _windows_from_weekly(weekly: list) -> list[Window]:
    out: list[Window] = []
    for w in weekly or []:
        try:
            out.append(
                Window(
                    weekday=int(w["weekday"]),
                    open_minute=int(w["open_minute"]),
                    close_minute=int(w["close_minute"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _overrides_from_json(overrides: list) -> list[DateOverride]:
    out: list[DateOverride] = []
    for ov in overrides or []:
        try:
            d = date.fromisoformat(ov["date"])
            windows = tuple(((int(pair[0]), int(pair[1])) for pair in ov.get("windows") or []))
            out.append(DateOverride(on_date=d, windows=windows))
        except (KeyError, TypeError, ValueError):
            continue
    return out


async def _load_member_availability(
    db: AsyncSession,
    *,
    cal: Calendar,
    range_start: date,
    range_end: date,
    exclude_booking_id: uuid.UUID | None = None,
) -> list[MemberAvailability]:
    members = list(
        (await db.execute(select(CalendarMember).where(CalendarMember.calendar_id == cal.id)))
        .scalars()
        .all()
    )
    if not members:
        return []
    schedules = (
        (
            await db.execute(
                select(AvailabilitySchedule).where(AvailabilitySchedule.calendar_id == cal.id)
            )
        )
        .scalars()
        .all()
    )
    by_member = {s.member_user_id: s for s in schedules if s.member_user_id is not None}
    default_sched = next((s for s in schedules if s.member_user_id is None), None)
    win_start = datetime.combine(range_start, datetime.min.time(), tzinfo=UTC) - timedelta(days=1)
    win_end = datetime.combine(range_end, datetime.max.time(), tzinfo=UTC) + timedelta(days=1)
    busy_conds = [
        Booking.calendar_id == cal.id,
        Booking.status.in_(("confirmed", "rescheduled", "showed")),
        Booking.start_utc < win_end,
        Booking.end_utc > win_start,
    ]
    if exclude_booking_id is not None:
        busy_conds.append(Booking.id != exclude_booking_id)
    busy_rows = (await db.execute(select(Booking).where(*busy_conds))).scalars().all()
    busy_by_member: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
    for b in busy_rows:
        if b.assigned_member_user_id is not None:
            busy_by_member.setdefault(b.assigned_member_user_id, []).append(
                (b.start_utc, b.end_utc)
            )
    org_settings = await cc.load_org_settings(db, cal.org_id)
    external_busy = await _external_busy_by_member(
        db, members=members, org_settings=org_settings, range_start=range_start, range_end=range_end
    )
    out: list[MemberAvailability] = []
    for m in members:
        sched = by_member.get(m.member_user_id) or default_sched
        tz = (sched.timezone if sched else None) or m.timezone or "UTC"
        weekly = _windows_from_weekly(sched.weekly if sched else [])
        overrides = _overrides_from_json(sched.overrides if sched else [])
        booked_busy = busy_by_member.get(m.member_user_id, [])
        busy = booked_busy + external_busy.get(m.member_user_id, [])
        last_booked = max((e for _, e in booked_busy), default=None)
        out.append(
            MemberAvailability(
                member_id=m.member_user_id,
                tz=tz,
                windows=weekly,
                overrides=overrides,
                busy=busy,
                priority=float(m.priority),
                is_primary=m.is_primary,
                booking_count=len(booked_busy),
                last_booked_at=last_booked,
            )
        )
    return out


def _merge_booking_meta(booking: Booking, updates: dict) -> None:
    fresh = dict(booking.meta or {})
    fresh.update(updates)
    booking.meta = fresh


def _sync_member_key(booking: Booking):
    return booking.assigned_member_user_id or "org"


META_FAILURES_KEY = "google_sync_failures"


def _google_failed_ops(booking: Booking) -> set:
    return booking.__dict__.setdefault("_google_failed_ops", set())


def _note_sync_warning(booking: Booking, operation: str, code: str) -> None:
    notes = booking.__dict__.setdefault("_sync_warnings", [])
    notes.append(
        {
            "operation": operation,
            "code": code,
            "message": sync_health.operator_message(operation, code),
        }
    )


async def _record_sync_failure(
    db: AsyncSession, *, booking: Booking, operation: str, code: str
) -> None:
    member_key = _sync_member_key(booking)
    code = sync_health.sanitize_code(code)
    await sync_health.record_failure(
        db, org_id=booking.org_id, member_user_id=member_key, operation=operation, code=code
    )
    _google_failed_ops(booking).add(operation)
    _note_sync_warning(booking, operation, code)
    try:
        meta = dict(booking.meta or {})
        failures = dict(meta.get(META_FAILURES_KEY) or {})
        failures[operation] = {"code": code, "at": datetime.now(timezone.utc).isoformat()}
        meta[META_FAILURES_KEY] = failures
        booking.meta = meta
    except Exception:
        logger.warning("booking.sync.meta_stamp_failed op=%s", operation)


async def _clear_sync_failure(db: AsyncSession, *, booking: Booking, operation: str) -> None:
    if operation in _google_failed_ops(booking):
        return
    await sync_health.clear_failure(
        db, org_id=booking.org_id, member_user_id=_sync_member_key(booking), operation=operation
    )
    try:
        meta = dict(booking.meta or {})
        failures = dict(meta.get(META_FAILURES_KEY) or {})
        if operation in failures:
            failures.pop(operation)
            if failures:
                meta[META_FAILURES_KEY] = failures
            else:
                meta.pop(META_FAILURES_KEY, None)
            booking.meta = meta
    except Exception:
        logger.warning("booking.sync.meta_clear_failed op=%s", operation)


def booking_sync_warnings(booking) -> list[dict]:
    staged = list(booking.__dict__.get("_sync_warnings") or [])
    seen = {w.get("operation") for w in staged if isinstance(w, dict)}
    out = [dict(w) for w in staged if isinstance(w, dict)]
    try:
        persisted = (booking.meta or {}).get(META_FAILURES_KEY) or {}
        if isinstance(persisted, dict):
            for operation, entry in persisted.items():
                if operation in seen or operation not in sync_health.OPERATIONS:
                    continue
                code = sync_health.sanitize_code(
                    entry.get("code") if isinstance(entry, dict) else None
                )
                out.append(
                    {
                        "operation": operation,
                        "code": code,
                        "message": sync_health.operator_message(operation, code),
                    }
                )
    except Exception:
        logger.warning("booking.sync.warnings_render_failed")
    return out


def _sync_enabled(member: CalendarMember, org_settings: dict | None) -> bool:
    cfg = member.sync_config or {}
    if isinstance(cfg, dict) and cfg.get("enabled"):
        return True
    return cc.member_is_connected(org_settings, member.member_user_id)


def _write_calendar_id(member: CalendarMember, org_settings: dict | None) -> str:
    sel = cc.member_write_calendar_id(org_settings, member.member_user_id)
    if sel:
        return sel
    cfg = member.sync_config or {}
    return (cfg.get("google_calendar_id") if isinstance(cfg, dict) else None) or "primary"


async def _member_conflict_calendar_ids(
    access_token: str, member: CalendarMember, org_settings: dict | None
) -> list[str]:
    selected = cc.member_conflict_calendar_ids(org_settings, member.member_user_id)
    if selected:
        return selected
    from src.integrations import google_calendar

    floor = _write_calendar_id(member, org_settings)
    ids = [floor]
    try:
        for entry in await google_calendar.list_calendars(access_token):
            cid = entry.get("id")
            if cid and entry.get("accessRole") in ("owner", "writer") and (cid not in ids):
                ids.append(cid)
    except Exception:
        pass
    return ids


async def _member_freebusy_token(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    member: CalendarMember,
    org_settings: dict | None,
    token_cache: dict[uuid.UUID, str | None],
) -> str | None:
    from src.services.email_accounts import member_or_canonical_account

    try:
        login_email = await _assigned_member_email(db, member.member_user_id)
        member_email = cc.member_connected_email(org_settings, member.member_user_id) or login_email
        acct = await member_or_canonical_account(
            db, org_id, member_email, require_scope="calendar.readonly"
        )
        if acct is None:
            return None
        if acct.id in token_cache:
            return token_cache[acct.id]
        token = await fresh_access_token(db, acct)
        token_cache[acct.id] = token
        return token
    except Exception as exc:
        logger.warning(
            "booking.sync.member_token_failed org=%s member=%s %s",
            org_id,
            member.member_user_id,
            type(exc).__name__,
        )
        return None


async def _external_busy_by_member(
    db: AsyncSession,
    *,
    members: list[CalendarMember],
    org_settings: dict | None,
    range_start: date,
    range_end: date,
) -> dict[uuid.UUID, list[tuple[datetime, datetime]]]:
    synced = [m for m in members if _sync_enabled(m, org_settings)]
    if not synced:
        return {}
    org_id = synced[0].org_id
    from src.integrations import google_calendar

    time_min = datetime.combine(range_start, datetime.min.time(), tzinfo=UTC)
    time_max = datetime.combine(range_end, datetime.max.time(), tzinfo=UTC)
    token_cache: dict[uuid.UUID, str | None] = {}
    out: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
    for m in synced:
        token = await _member_freebusy_token(
            db, org_id=org_id, member=m, org_settings=org_settings, token_cache=token_cache
        )
        if not token:
            await sync_health.record_failure(
                db,
                org_id=org_id,
                member_user_id=m.member_user_id,
                operation="busy",
                code="token_unavailable",
            )
            continue
        try:
            cal_ids = await _member_conflict_calendar_ids(token, m, org_settings)
            unverified: list[str] = []
            busy = await google_calendar.freebusy(
                access_token=token,
                calendar_ids=cal_ids,
                time_min=time_min,
                time_max=time_max,
                unverified_ids=unverified,
            )
        except Exception as exc:
            logger.warning("booking.sync.freebusy_error org=%s %s", org_id, type(exc).__name__)
            busy = None
            unverified = []
        if busy is None:
            await sync_health.record_failure(
                db,
                org_id=org_id,
                member_user_id=m.member_user_id,
                operation="busy",
                code="busy_unverified",
            )
            continue
        if unverified:
            await sync_health.record_failure(
                db,
                org_id=org_id,
                member_user_id=m.member_user_id,
                operation="busy",
                code="busy_unverified",
            )
        else:
            await sync_health.clear_failure(
                db, org_id=org_id, member_user_id=m.member_user_id, operation="busy"
            )
        if busy:
            out[m.member_user_id] = busy
    return out


async def _member_push_token(
    db: AsyncSession, *, org_id: uuid.UUID, member: CalendarMember, org_settings: dict | None
) -> str | None:
    from src.services.email_accounts import member_or_canonical_account

    try:
        login_email = await _assigned_member_email(db, member.member_user_id)
        member_email = cc.member_connected_email(org_settings, member.member_user_id) or login_email
        acct = await member_or_canonical_account(
            db, org_id, member_email, require_scope="calendar.events"
        )
        if acct is not None and (acct.email or "").lower() == (member_email or "").lower():
            token = await _token_for_account_email(db, org_id=org_id, email=member_email)
            if token:
                return token
    except Exception as exc:
        logger.warning("booking.push.member_token_failed org=%s %s", org_id, type(exc).__name__)
    return await _org_google_token(db, org_id)


async def _push_event_for_booking(
    db: AsyncSession, *, booking: Booking, contact: Contact | None
) -> bool | None:
    member_id = booking.assigned_member_user_id
    if member_id is None:
        return None
    member = (
        await db.execute(
            select(CalendarMember).where(
                CalendarMember.calendar_id == booking.calendar_id,
                CalendarMember.member_user_id == member_id,
            )
        )
    ).scalar_one_or_none()
    org_settings = await cc.load_org_settings(db, booking.org_id)
    if member is None or not _sync_enabled(member, org_settings):
        return None
    calendar_id = _write_calendar_id(member, org_settings)
    meta = dict(booking.meta or {})
    if meta.get("google_event_id") and (
        meta.get("meet_calendar_id") in (calendar_id, "primary") or calendar_id == "primary"
    ):
        return None
    token = await _member_push_token(
        db, org_id=booking.org_id, member=member, org_settings=org_settings
    )
    if not token:
        await _record_sync_failure(
            db, booking=booking, operation="create", code="token_unavailable"
        )
        return False
    from src.integrations import google_calendar

    event_id = await google_calendar.create_event(
        access_token=token,
        calendar_id=calendar_id,
        summary=booking.title,
        start=booking.start_utc,
        end=booking.end_utc,
        attendee_email=contact.email if contact else None,
        timezone=booking.timezone or "UTC",
        description=contact.full_name if contact else None,
    )
    if not event_id:
        await _record_sync_failure(db, booking=booking, operation="create", code="provider_error")
        return False
    _merge_booking_meta(booking, {"sync_event_id": event_id, "sync_calendar_id": calendar_id})
    await db.flush()
    await _clear_sync_failure(db, booking=booking, operation="create")
    return True


async def _patch_synced_event(db: AsyncSession, *, booking: Booking) -> bool | None:
    meta = booking.meta or {}
    event_id = meta.get("sync_event_id")
    if not event_id:
        return None
    token = await _org_google_token(db, booking.org_id)
    if not token:
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="token_unavailable"
        )
        return False
    from src.integrations import google_calendar

    patched = await google_calendar.patch_event_times(
        access_token=token,
        event_id=event_id,
        start=booking.start_utc,
        end=booking.end_utc,
        timezone=booking.timezone or "UTC",
        calendar_id=meta.get("sync_calendar_id") or "primary",
    )
    if not patched:
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="provider_error"
        )
        return False
    await _clear_sync_failure(db, booking=booking, operation="reschedule")
    return True


async def _delete_synced_event(db: AsyncSession, *, booking: Booking) -> bool | None:
    meta = booking.meta or {}
    event_id = meta.get("sync_event_id")
    if not event_id:
        return None
    token = await _org_google_token(db, booking.org_id)
    if not token:
        await _record_sync_failure(
            db, booking=booking, operation="cancel", code="token_unavailable"
        )
        return False
    from src.integrations import google_calendar

    deleted = await google_calendar.delete_event(
        access_token=token, event_id=event_id, calendar_id=meta.get("sync_calendar_id") or "primary"
    )
    if not deleted:
        await _record_sync_failure(db, booking=booking, operation="cancel", code="provider_error")
        return False
    await _clear_sync_failure(db, booking=booking, operation="cancel")
    return True


async def _bookings_per_day(
    db: AsyncSession,
    *,
    cal: Calendar,
    range_start: date,
    range_end: date,
    exclude_booking_id: uuid.UUID | None = None,
) -> dict[date, int]:
    conds = [
        Booking.calendar_id == cal.id,
        Booking.status.in_(("confirmed", "rescheduled", "showed")),
    ]
    if exclude_booking_id is not None:
        conds.append(Booking.id != exclude_booking_id)
    rows = (await db.execute(select(Booking.start_utc).where(*conds))).scalars().all()
    counts: dict[date, int] = {}
    for s in rows:
        d = s.astimezone(UTC).date()
        if range_start <= d <= range_end:
            counts[d] = counts.get(d, 0) + 1
    return counts


async def _required_resources_for_event_type(
    db: AsyncSession, *, event_type: EventType
) -> dict[uuid.UUID, int]:
    rows = (
        (
            await db.execute(
                select(EventTypeResource).where(EventTypeResource.event_type_id == event_type.id)
            )
        )
        .scalars()
        .all()
    )
    return {r.calendar_resource_id: max(int(r.quantity_required), 1) for r in rows}


async def _load_resource_availability(
    db: AsyncSession,
    *,
    resource_ids: list[uuid.UUID],
    range_start: date,
    range_end: date,
    exclude_booking_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, ResourceAvailability]:
    if not resource_ids:
        return {}
    resources = (
        (
            await db.execute(
                select(CalendarResource).where(
                    CalendarResource.id.in_(resource_ids), CalendarResource.is_active.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    if not resources:
        return {}
    win_start = datetime.combine(range_start, datetime.min.time(), tzinfo=UTC) - timedelta(days=1)
    win_end = datetime.combine(range_end, datetime.max.time(), tzinfo=UTC) + timedelta(days=1)
    rows = (
        await db.execute(
            select(ResourceBooking.calendar_resource_id, Booking.start_utc, Booking.end_utc)
            .join(Booking, Booking.id == ResourceBooking.booking_id)
            .where(
                ResourceBooking.calendar_resource_id.in_([r.id for r in resources]),
                Booking.status.in_(("confirmed", "rescheduled", "showed")),
                Booking.start_utc < win_end,
                Booking.end_utc > win_start,
                *((Booking.id != exclude_booking_id,) if exclude_booking_id is not None else ()),
            )
        )
    ).all()
    busy_by_res: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
    for res_id, s, e in rows:
        busy_by_res.setdefault(res_id, []).append((s, e))
    return {
        r.id: ResourceAvailability(
            resource_id=r.id, quantity=max(int(r.quantity), 0), busy=busy_by_res.get(r.id, [])
        )
        for r in resources
    }


async def compute_available_slots(
    db: AsyncSession,
    *,
    cal: Calendar,
    event_type: EventType,
    range_start: date,
    range_end: date,
    now: datetime | None = None,
    apply_resources: bool = False,
    exclude_booking_id: uuid.UUID | None = None,
) -> list[dict]:
    now = now or datetime.now(UTC)
    members = await _load_member_availability(
        db,
        cal=cal,
        range_start=range_start,
        range_end=range_end,
        exclude_booking_id=exclude_booking_id,
    )
    per_day = await _bookings_per_day(
        db,
        cal=cal,
        range_start=range_start,
        range_end=range_end,
        exclude_booking_id=exclude_booking_id,
    )
    required_resources: dict[uuid.UUID, int] | None = None
    resources: dict[uuid.UUID, ResourceAvailability] | None = None
    if apply_resources:
        required_resources = await _required_resources_for_event_type(db, event_type=event_type)
        if required_resources:
            resources = await _load_resource_availability(
                db,
                resource_ids=list(required_resources.keys()),
                range_start=range_start,
                range_end=range_end,
                exclude_booking_id=exclude_booking_id,
            )
        else:
            required_resources = None
    spec = _spec_from_event_type(event_type, cal)
    slots = compute_slots(
        spec=spec,
        members=members,
        range_start=range_start,
        range_end=range_end,
        now=now,
        bookings_per_day=per_day,
        resources=resources,
        required_resources=required_resources,
    )
    return [
        {
            "start": s.start.astimezone(UTC).isoformat(),
            "end": s.end.astimezone(UTC).isoformat(),
            "seats_remaining": s.seats_remaining,
            "member_ids": [str(m) for m in s.member_ids],
        }
        for s in slots
    ]


def _new_token() -> str:
    return secrets.token_urlsafe(24)[:48]


async def _is_slot_free(
    db: AsyncSession,
    *,
    cal: Calendar,
    member_id: uuid.UUID | None,
    start: datetime,
    end: datetime,
    exclude_booking_id: uuid.UUID | None = None,
) -> bool:
    del member_id
    await db.execute(
        text("SELECT id FROM crm.calendars WHERE id = :cal_id FOR UPDATE"), {"cal_id": cal.id}
    )
    conds = [
        Booking.calendar_id == cal.id,
        Booking.status.in_(("confirmed", "rescheduled", "showed")),
        Booking.start_utc < end,
        Booking.end_utc > start,
    ]
    if exclude_booking_id is not None:
        conds.append(Booking.id != exclude_booking_id)
    existing = (await db.execute(select(Booking.id).where(and_(*conds)))).first()
    return existing is None


async def _appointment_activity_meta(
    booking: Booking, *, contact: Contact | None, status: str
) -> dict:
    meta = {
        "uid": str(booking.id),
        "status": status,
        "start": booking.start_utc.astimezone(UTC).isoformat(),
        "end": booking.end_utc.astimezone(UTC).isoformat(),
        "attendee_email": contact.email if contact else None,
        "attendee_name": contact.full_name if contact else None,
        "event_type": str(booking.event_type_id),
        "source": "native",
        "engine": "native",
    }
    if booking.assigned_member_user_id is not None:
        meta["target_user_id"] = str(booking.assigned_member_user_id)
    return meta


async def _send_confirmation_sms(
    db: AsyncSession, *, booking: Booking, contact: Contact | None, text: str
) -> None:
    if contact is None or not contact.phone:
        return
    org_id = booking.org_id
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        return
    sms_from = tenant.sms_number or tenant.primary_number
    try:
        from src.integrations.telephony import send_sms

        result = await send_sms(
            db=db, location_id=tenant.location_id, to=contact.phone, body=text, from_number=sms_from,
            booking_id=booking.id if booking.source == "public" else None,
        )
    except Exception as exc:
        logger.warning("booking.sms.error org=%s %s", org_id, type(exc).__name__)
        return
    if not result.get("provider_message_id"):
        return
    from sqlalchemy import text as sa_text

    try:
        row = (
            await db.execute(
                sa_text(
                    "INSERT INTO crm.conversations (id, org_id, contact_id, channel, unread_count, status, starred, created_at) VALUES (:id, :org_id, :contact_id, 'sms', 0, 'open', false, now()) ON CONFLICT (org_id, contact_id, channel) DO NOTHING RETURNING id"
                ),
                {"id": uuid.uuid4(), "org_id": org_id, "contact_id": contact.id},
            )
        ).first()
        if row is not None:
            conv_id = row[0]
        else:
            conv_id = (
                await db.execute(
                    sa_text(
                        "SELECT id FROM crm.conversations WHERE org_id = :org_id AND contact_id = :contact_id AND channel = 'sms'"
                    ),
                    {"org_id": org_id, "contact_id": contact.id},
                )
            ).scalar_one()
        await record(
            db,
            org_id=org_id,
            contact_id=contact.id,
            kind="sms",
            direction="outbound",
            body=text,
            actor="system",
            conversation_id=conv_id,
            provider_message_id=result.get("provider_message_id"),
            meta={
                "status": result.get("status", "queued"),
                "from_number": sms_from,
                "to_number": contact.phone,
                "source": "booking",
            },
        )
        await db.execute(
            sa_text(
                "UPDATE crm.conversations SET last_message_at = now(), last_message_preview = :preview WHERE id = :id"
            ),
            {"preview": text[:280], "id": conv_id},
        )
        await db.flush()
    except Exception as exc:
        logger.warning("booking.sms.thread_error org=%s %s", org_id, type(exc).__name__)


def _friendly_when(booking: Booking) -> str:
    from zoneinfo import ZoneInfo

    tzname = booking.timezone or "UTC"
    try:
        tz = ZoneInfo(tzname)
    except Exception:
        tz = UTC
    local = booking.start_utc.astimezone(tz)
    return f"{local:%a %b %d, %Y at %I:%M %p %Z}"


async def _bump_ics_sequence(db: AsyncSession, booking: Booking) -> None:
    seq = int((booking.meta or {}).get("ics_sequence", 0)) + 1
    _merge_booking_meta(booking, {"ics_sequence": seq})
    await db.flush()


async def _send_confirmation_email(
    db: AsyncSession, *, booking: Booking, contact: Contact | None, meet_link: str | None, kind: str
) -> None:
    from src.services import ics as ics_builder
    from src.services.email_accounts import canonical_org_account

    booker_email = (contact.email if contact else None) or None
    host_email = await _assigned_member_email(db, booking.assigned_member_user_id)
    recipients = [e for e in dict.fromkeys([booker_email, host_email]) if e]
    if not recipients:
        return
    acct = await canonical_org_account(db, booking.org_id, require_scope="gmail.send")
    if acct is None:
        return
    try:
        token = await fresh_access_token(db, acct)
    except Exception as exc:
        logger.warning("booking.email.token_failed org=%s %s", booking.org_id, type(exc).__name__)
        return
    from src.integrations import google_mail

    is_cancel = kind == "cancelled"
    has_google_invite = (booking.meta or {}).get("meet_provider") == "google_meet"
    method = "CANCEL" if is_cancel else "REQUEST"
    status_ics = "CANCELLED" if is_cancel else "CONFIRMED"
    sequence = int((booking.meta or {}).get("ics_sequence", 0))
    uid = f"crm-booking-{booking.id}@example.com"
    when = _friendly_when(booking)
    attendees: list[tuple[str, str | None]] = []
    if booker_email:
        attendees.append((booker_email, contact.full_name if contact else None))
    if host_email and host_email != booker_email:
        attendees.append((host_email, None))
    descr = []
    if meet_link:
        descr.append(f"Join: {meet_link}")
    descr.append(f"When: {when}")
    ics_body = ics_builder.build_ics(
        uid=uid,
        dtstart=booking.start_utc,
        dtend=booking.end_utc,
        summary=booking.title,
        organizer_email=acct.email,
        organizer_name=f"{product_settings.app_name}",
        attendees=attendees,
        description="\n".join(descr),
        location=meet_link or None,
        url=meet_link or None,
        method=method,
        status=status_ics,
        sequence=sequence,
    )
    verb = {"booked": "Confirmed", "rescheduled": "Updated", "cancelled": "Cancelled"}.get(
        kind, "Confirmed"
    )
    subject = f"{verb}: {booking.title}" if is_cancel else f"{verb}: {booking.title} - {when}"
    if is_cancel:
        body_text = f'Your appointment "{booking.title}" has been cancelled.'
    else:
        lines = [
            f"Your appointment is {('updated' if kind == 'rescheduled' else 'confirmed')}.",
            "",
            f"What: {booking.title}",
            f"When: {when}",
        ]
        if meet_link:
            lines.append(f"Join: {meet_link}")
        if not has_google_invite:
            lines += ["", "The calendar invite is attached."]
        body_text = "\n".join(lines)
    booker_res: dict | None = None
    for to in recipients:
        try:
            res = await google_mail.send_email(
                from_email=acct.email,
                access_token=token,
                to=to,
                subject=subject,
                body_text=body_text,
                ics=None if has_google_invite else ics_body,
                ics_method=None if has_google_invite else method,
            )
            logger.info('booking.email.%s org=%s booking=%s status=%s', kind, booking.org_id, booking.id, res.get('status'))
            if booker_email and to == booker_email:
                booker_res = res
        except Exception as exc:
            logger.warning("booking.email.send_error org=%s %s", booking.org_id, type(exc).__name__)
    if contact is not None and booker_email and (booker_res is not None):
        try:
            row = (
                await db.execute(
                    text(
                        "INSERT INTO crm.conversations (id, org_id, contact_id, channel, unread_count, status, starred, created_at) VALUES (:id, :org_id, :contact_id, 'email', 0, 'open', false, now()) ON CONFLICT (org_id, contact_id, channel) DO NOTHING RETURNING id"
                    ),
                    {"id": uuid.uuid4(), "org_id": booking.org_id, "contact_id": contact.id},
                )
            ).first()
            if row is not None:
                conv_id = row[0]
            else:
                conv_id = (
                    await db.execute(
                        text(
                            "SELECT id FROM crm.conversations WHERE org_id = :org_id AND contact_id = :contact_id AND channel = 'email'"
                        ),
                        {"org_id": booking.org_id, "contact_id": contact.id},
                    )
                ).scalar_one()
            await record(
                db,
                org_id=booking.org_id,
                contact_id=contact.id,
                kind="email",
                direction="outbound",
                body=body_text,
                actor="system",
                conversation_id=conv_id,
                provider_message_id=booker_res.get("message_id"),
                meta={
                    "status": booker_res.get("status", "failed"),
                    "subject": subject,
                    "from_email": acct.email,
                    "to_email": booker_email,
                    "thread_id": booker_res.get("thread_id"),
                    "source": "booking",
                },
            )
            await db.execute(
                text(
                    "UPDATE crm.conversations SET last_message_at = now(), last_message_preview = :preview WHERE id = :id"
                ),
                {
                    "preview": (f"{subject} - {body_text}" if subject else body_text)[:280],
                    "id": conv_id,
                },
            )
            await db.flush()
        except Exception as exc:
            logger.warning("booking.email.thread_error org=%s %s", booking.org_id, type(exc).__name__)


def _wants_google_meet(event_type: EventType) -> bool:
    cfg = event_type.location_config or {}
    return isinstance(cfg, dict) and cfg.get("type") == "google_meet"


async def _org_google_token(db: AsyncSession, org_id: uuid.UUID) -> str | None:
    acct = await canonical_org_account(db, org_id, require_scope="calendar.events")
    if acct is None:
        return None
    try:
        return await fresh_access_token(db, acct)
    except Exception as exc:
        logger.warning("booking.meet.token_failed org=%s %s", org_id, type(exc).__name__)
        return None


async def _token_for_account_email(
    db: AsyncSession, *, org_id: uuid.UUID, email: str | None
) -> str | None:
    if not email:
        return None
    from src.core.models.email_account import EmailAccount

    acct = (
        (
            await db.execute(
                select(EmailAccount).where(
                    EmailAccount.org_id == org_id, func.lower(EmailAccount.email) == email.lower()
                )
            )
        )
        .scalars()
        .first()
    )
    if acct is None:
        return None
    try:
        return await fresh_access_token(db, acct)
    except Exception as exc:
        logger.warning("booking.meet.account_token_failed org=%s %s", org_id, type(exc).__name__)
        return None


async def _resolve_meet_writer(
    db: AsyncSession, *, booking: Booking
) -> tuple[str | None, str, str | None, str | None]:
    member_id = booking.assigned_member_user_id
    org_settings = await cc.load_org_settings(db, booking.org_id)
    login_email = await _assigned_member_email(db, member_id) if member_id else None
    member_email = (
        cc.member_connected_email(org_settings, member_id) if member_id else None
    ) or login_email
    if member_email:
        from src.services.email_accounts import member_or_canonical_account

        acct = await member_or_canonical_account(
            db, booking.org_id, member_email, require_scope="calendar.events"
        )
        if acct is not None and (acct.email or "").lower() == member_email.lower():
            member = (
                await db.execute(
                    select(CalendarMember).where(
                        CalendarMember.calendar_id == booking.calendar_id,
                        CalendarMember.member_user_id == member_id,
                    )
                )
            ).scalar_one_or_none()
            calendar_id = (
                _write_calendar_id(member, org_settings) if member is not None else "primary"
            )
            token = await _token_for_account_email(db, org_id=booking.org_id, email=member_email)
            if token:
                return (token, calendar_id, None, member_email)
    token = await _org_google_token(db, booking.org_id)
    return (token, "primary", member_email, None)


async def _assigned_member_email(db: AsyncSession, user_id) -> str | None:
    if not user_id:
        return None
    try:
        row = (
            await db.execute(
                text("SELECT email FROM auth.users WHERE id = :uid"), {"uid": str(user_id)}
            )
        ).fetchone()
        return row[0] if row else None
    except Exception as exc:
        logger.warning("booking.meet.host_lookup_failed %s", type(exc).__name__)
        return None


def _jitsi_link(booking: Booking) -> str:
    import hashlib

    h = hashlib.sha256(f"crm-booking-{booking.id}".encode()).hexdigest()[:16]
    return f"https://meet.jit.si/Meeting-{h}"


async def _create_meet_for_booking(
    db: AsyncSession, *, booking: Booking, event_type: EventType, contact: Contact | None
) -> str | None:
    if not _wants_google_meet(event_type):
        return None
    meet_updates: dict = {}
    google_url: str | None = None
    token, calendar_id, host_email, account_email = await _resolve_meet_writer(db, booking=booking)
    if token:
        from src.integrations import google_calendar

        try:
            result = await google_calendar.create_meet_event(
                access_token=token,
                summary=booking.title,
                start=booking.start_utc,
                end=booking.end_utc,
                attendee_email=contact.email if contact else None,
                timezone=booking.timezone or "UTC",
                request_id=str(booking.id),
                host_email=host_email,
                calendar_id=calendar_id,
            )
        except Exception as exc:
            logger.warning("booking.meet.google_failed org=%s %s", booking.org_id, type(exc).__name__)
            result = None
        if result:
            meet_updates["google_event_id"] = result["event_id"]
            meet_updates["meet_link"] = result["meet_url"]
            meet_updates["meet_provider"] = "google_meet"
            meet_updates["meet_calendar_id"] = calendar_id
            meet_updates["meet_account_email"] = account_email
            google_url = result["meet_url"]
            await _clear_sync_failure(db, booking=booking, operation="create")
        else:
            await _record_sync_failure(
                db, booking=booking, operation="create", code="provider_error"
            )
    elif booking.assigned_member_user_id is not None:
        org_settings = await cc.load_org_settings(db, booking.org_id)
        if cc.member_is_connected(org_settings, booking.assigned_member_user_id):
            await _record_sync_failure(
                db, booking=booking, operation="create", code="token_unavailable"
            )
    if not google_url:
        meet_updates["meet_link"] = _jitsi_link(booking)
        meet_updates["meet_provider"] = "jitsi"
        logger.info("booking.meet.jitsi org=%s booking=%s", booking.org_id, booking.id)
    _merge_booking_meta(booking, meet_updates)
    await db.flush()
    return (booking.meta or {}).get("meet_link")


async def _delete_meet_for_booking(db: AsyncSession, *, booking: Booking) -> bool | None:
    meta = booking.meta or {}
    event_id = meta.get("google_event_id")
    if not event_id:
        return None
    token = await _token_for_account_email(
        db, org_id=booking.org_id, email=meta.get("meet_account_email")
    ) or await _org_google_token(db, booking.org_id)
    if not token:
        await _record_sync_failure(
            db, booking=booking, operation="cancel", code="token_unavailable"
        )
        return False
    from src.integrations import google_calendar

    deleted = await google_calendar.delete_event(
        access_token=token, event_id=event_id, calendar_id=meta.get("meet_calendar_id") or "primary"
    )
    if not deleted:
        await _record_sync_failure(db, booking=booking, operation="cancel", code="provider_error")
        return False
    await _clear_sync_failure(db, booking=booking, operation="cancel")
    return True


async def _patch_meet_for_booking(db: AsyncSession, *, booking: Booking) -> str | None:
    meta = booking.meta or {}
    event_id = meta.get("google_event_id")
    stored = meta.get("meet_link")
    if not event_id:
        return stored
    token = await _token_for_account_email(
        db, org_id=booking.org_id, email=meta.get("meet_account_email")
    ) or await _org_google_token(db, booking.org_id)
    if not token:
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="token_unavailable"
        )
        return stored
    from src.integrations import google_calendar

    patched = await google_calendar.patch_event_times(
        access_token=token,
        event_id=event_id,
        start=booking.start_utc,
        end=booking.end_utc,
        timezone=booking.timezone or "UTC",
        calendar_id=meta.get("meet_calendar_id") or "primary",
    )
    if not patched:
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="provider_error"
        )
        return stored
    await _clear_sync_failure(db, booking=booking, operation="reschedule")
    return stored


async def _required_resources_with_capacity(
    db: AsyncSession, *, event_type: EventType, start: datetime, end: datetime
) -> dict[uuid.UUID, int]:
    from src.services.scheduling._slot_engine import resource_free

    required = await _required_resources_for_event_type(db, event_type=event_type)
    if not required:
        return {}
    avail = await _load_resource_availability(
        db, resource_ids=list(required.keys()), range_start=start.date(), range_end=end.date()
    )
    for res_id, need in required.items():
        res = avail.get(res_id) or ResourceAvailability(resource_id=res_id, quantity=0, busy=[])
        if not resource_free(start=start, end=end, required=need, resource=res):
            raise ValueError("resource_unavailable")
    return required


async def _lock_required_resources(db: AsyncSession, resource_ids: list[uuid.UUID]) -> None:
    ordered = sorted({rid for rid in resource_ids})
    if not ordered:
        return
    params = {f"id{i}": rid for i, rid in enumerate(ordered)}
    placeholders = ", ".join((f":id{i}" for i in range(len(ordered))))
    await db.execute(
        text(
            f"SELECT id FROM crm.calendar_resources WHERE id IN ({placeholders}) ORDER BY id FOR UPDATE"
        ),
        params,
    )


KICKOFF_EVENT_SLUG = "kickoff-call"


async def _maybe_post_precall_brief(
    db: AsyncSession, *, booking: Booking, event_type: EventType, contact: Contact | None
) -> None:
    if (event_type.slug or "").lower() == KICKOFF_EVENT_SLUG:
        return
    try:
        from src.services.precall_brief import build_precall_brief

        brief = build_precall_brief(contact)
        if not brief.get("has_data"):
            return
        _merge_booking_meta(booking, {"precall_brief": brief.get("text", "")})
        await db.flush()
        if contact is not None:
            await record(
                db,
                org_id=booking.org_id,
                contact_id=contact.id,
                kind="note",
                body=brief.get("text", ""),
                actor="system",
                meta={"source": "precall_brief", "booking_id": str(booking.id)},
            )
    except Exception as exc:
        logger.warning(
            "booking.precall_brief.failed org=%s booking=%s %s",
            booking.org_id,
            booking.id,
            type(exc).__name__,
        )


async def create_booking(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    cal: Calendar,
    event_type: EventType,
    contact: Contact | None,
    start: datetime,
    timezone_name: str,
    source: str = "api",
    member_id: uuid.UUID | None = None,
    booked_by: uuid.UUID | None = None,
    form_data: dict | None = None,
    notify: bool = True,
    apply_resources: bool = False,
    sms_consent_wording: str | None = None,
) -> Booking:
    end = start + timedelta(minutes=event_type.duration_min)
    required_resources: dict[uuid.UUID, int] = {}
    if apply_resources:
        required_resources = await _required_resources_with_capacity(
            db, event_type=event_type, start=start.astimezone(UTC), end=end.astimezone(UTC)
        )
    chosen = member_id
    if chosen is None:
        members = await _load_member_availability(
            db, cal=cal, range_start=start.date(), range_end=start.date()
        )
        start_iso = start.astimezone(UTC).isoformat()
        slots = await compute_available_slots(
            db,
            cal=cal,
            event_type=event_type,
            range_start=start.date(),
            range_end=start.date(),
            now=start - timedelta(minutes=max(event_type.min_notice_min, 0) + 1),
        )
        free_ids: set[str] = set()
        for s in slots:
            if s["start"] == start_iso:
                free_ids.update(s["member_ids"])
                break
        free = [m for m in members if str(m.member_id) in free_ids]
        if cal.calendar_type == "collective":
            picked = next((m for m in members if m.is_primary), members[0] if members else None)
        else:
            picked = select_round_robin(free or members, strategy=cal.rr_strategy)
        chosen = picked.member_id if picked else None
    if not await _is_slot_free(db, cal=cal, member_id=chosen, start=start, end=end):
        raise ValueError("slot_taken")
    if apply_resources and required_resources:
        await _lock_required_resources(db, list(required_resources.keys()))
        try:
            required_resources = await _required_resources_with_capacity(
                db, event_type=event_type, start=start.astimezone(UTC), end=end.astimezone(UTC)
            )
        except ValueError as exc:
            if str(exc) == "resource_unavailable":
                raise ValueError("slot_taken") from exc
            raise
    booking_meta: dict = {"form": form_data or {}}
    if booked_by is not None:
        booking_meta["booked_by"] = str(booked_by)
        try:
            async with db.begin_nested():
                name_row = (
                    await db.execute(
                        text(
                            "SELECT COALESCE(raw_user_meta_data->>'full_name', raw_user_meta_data->>'name', split_part(email, '@', 1)) AS name FROM auth.users WHERE id = :uid"
                        ),
                        {"uid": booked_by},
                    )
                ).fetchone()
            if name_row and name_row.name:
                booking_meta["booked_by_name"] = name_row.name
        except Exception as exc:
            logger.warning("booking.booked_by_name.failed %s", type(exc).__name__)
    booking = Booking(
        org_id=org_id,
        calendar_id=cal.id,
        event_type_id=event_type.id,
        contact_id=contact.id if contact else None,
        assigned_member_user_id=chosen,
        title=event_type.name or "Appointment",
        start_utc=start.astimezone(UTC),
        end_utc=end.astimezone(UTC),
        timezone=await org_display_tz(db, org_id),
        status="confirmed",
        source=source,
        reschedule_token=_new_token(),
        cancel_token=_new_token(),
        meta=booking_meta,
    )
    db.add(booking)
    await db.flush()
    if sms_consent_wording and contact and contact.phone and source == "public":
        from src.core.models.suppression import ConsentRecord
        db.add(ConsentRecord(org_id=org_id, contact_id=contact.id, channel="sms", status="granted",
                             source="public_booking", actor="contact", meta={
                                 "booking_id": str(booking.id), "destination": contact.phone,
                                 "wording": sms_consent_wording,
                             }))
        await db.flush()
    for res_id, need in required_resources.items():
        for _ in range(max(int(need), 1)):
            db.add(ResourceBooking(booking_id=booking.id, calendar_resource_id=res_id))
    if required_resources:
        await db.flush()
    act = await record(
        db,
        org_id=org_id,
        contact_id=contact.id if contact else None,
        kind="appointment",
        body=booking.title,
        actor="system",
        provider_message_id=f"native:{booking.id}",
        meta=await _appointment_activity_meta(booking, contact=contact, status="confirmed"),
    )
    booking.activity_id = act.id
    await db.flush()
    try:
        meet_link = await _create_meet_for_booking(
            db, booking=booking, event_type=event_type, contact=contact
        )
    except Exception as exc:
        logger.warning("booking.create.meet %s", type(exc).__name__)
        await _record_sync_failure(db, booking=booking, operation="create", code="provider_error")
        meet_link = (booking.meta or {}).get("meet_link")
    try:
        await _push_event_for_booking(db, booking=booking, contact=contact)
    except Exception as exc:
        logger.warning("booking.create.sync %s", type(exc).__name__)
        await _record_sync_failure(db, booking=booking, operation="create", code="provider_error")
    booked_data = {
        "contact_id": str(contact.id) if contact else None,
        "uid": str(booking.id),
        "title": booking.title,
        "start": booking.start_utc.isoformat(),
        "end": booking.end_utc.isoformat(),
        "tz": booking.timezone,
    }
    if meet_link:
        booked_data["meet_link"] = meet_link
    await emit_event(db, org_id=org_id, event="appointment_booked", data=booked_data)
    from src.services.outcome_tracking import assign_owner_on_booking

    await assign_owner_on_booking(db, booking=booking)
    from src.services.meta_capi import maybe_fire_schedule_capi

    await maybe_fire_schedule_capi(db, org_id=org_id, contact=contact, booking=booking)
    await _maybe_post_precall_brief(db, booking=booking, event_type=event_type, contact=contact)
    if notify:
        from src.services import friendly_date
        from src.services.automation_actions import render_template
        from src.services.booking_messages import get_booking_messages

        when = friendly_date.format_friendly(
            booking.start_utc.astimezone(UTC).isoformat(), booking.timezone
        )
        _tenant = (
            await db.execute(select(Tenant).where(Tenant.org_id == org_id))
        ).scalar_one_or_none()
        confirmation = get_booking_messages(_tenant)["confirmation"]
        confirmation_text = render_template(
            confirmation["text"],
            contact,
            extra={
                "when": when,
                "meet_link": meet_link or "",
                "contact_name": (contact.full_name if contact else "") or "",
                "title": booking.title or "",
            },
        )
        if confirmation.get("sms", True):
            await _send_confirmation_sms(db, booking=booking, contact=contact, text=confirmation_text)
        if confirmation.get("email", True):
            await _send_confirmation_email(
                db, booking=booking, contact=contact, meet_link=meet_link, kind="booked"
            )
    return booking


async def _lock_and_revalidate_presented_token(
    db: AsyncSession, booking: Booking, presented_token: str, *, column: str
) -> Booking:
    await db.execute(
        text("SELECT id FROM crm.bookings WHERE id = :id FOR UPDATE"), {"id": booking.id}
    )
    locked = await db.get(Booking, booking.id, populate_existing=True)
    live = None
    if locked is not None:
        live = locked.cancel_token if column == "cancel" else locked.reschedule_token
    if locked is None or locked.status == "cancelled" or not live or not presented_token or not compare_digest(live.encode(), presented_token.encode()):
        raise NotFound("invalid or expired link")
    return locked


async def reschedule_booking(
    db: AsyncSession,
    *,
    booking: Booking,
    cal: Calendar,
    event_type: EventType,
    new_start: datetime,
    contact: Contact | None,
    notify: bool = True,
    presented_token: str | None,
) -> Booking:
    if presented_token is not None:
        booking = await _lock_and_revalidate_presented_token(
            db, booking, presented_token, column="reschedule"
        )
    new_end = new_start + timedelta(minutes=event_type.duration_min)
    if not await _is_slot_free(
        db,
        cal=cal,
        member_id=booking.assigned_member_user_id,
        start=new_start,
        end=new_end,
        exclude_booking_id=booking.id,
    ):
        raise ValueError("slot_taken")
    booking.start_utc = new_start.astimezone(UTC)
    booking.end_utc = new_end.astimezone(UTC)
    booking.status = "rescheduled"
    booking.reschedule_token = _new_token()
    if presented_token is not None:
        booking.cancel_token = None
    await db.flush()
    try:
        await cancel_scheduled_by_key(
            db, org_id=booking.org_id, dedupe_key=f"appt:{booking.id}", prefix=True
        )
    except Exception as exc:
        logger.warning("booking.reschedule.cascade %s", type(exc).__name__)
    await record(
        db,
        org_id=booking.org_id,
        contact_id=booking.contact_id,
        kind="appointment",
        body=booking.title,
        actor="system",
        meta=await _appointment_activity_meta(booking, contact=contact, status="rescheduled"),
    )
    try:
        meet_link = await _patch_meet_for_booking(db, booking=booking)
    except Exception as exc:
        logger.warning("booking.reschedule.meet %s", type(exc).__name__)
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="provider_error"
        )
        meet_link = (booking.meta or {}).get("meet_link")
    try:
        await _patch_synced_event(db, booking=booking)
    except Exception as exc:
        logger.warning("booking.reschedule.sync %s", type(exc).__name__)
        await _record_sync_failure(
            db, booking=booking, operation="reschedule", code="provider_error"
        )
    resched_data = {
        "contact_id": str(booking.contact_id) if booking.contact_id else None,
        "uid": str(booking.id),
        "title": booking.title,
        "start": booking.start_utc.isoformat(),
        "end": booking.end_utc.isoformat(),
        "tz": booking.timezone,
    }
    if meet_link:
        resched_data["meet_link"] = meet_link
    await emit_event(db, org_id=booking.org_id, event="appointment_rescheduled", data=resched_data)
    if notify:
        from src.services import friendly_date

        when = friendly_date.format_friendly(
            booking.start_utc.astimezone(UTC).isoformat(), booking.timezone
        )
        await _send_confirmation_sms(
            db,
            booking=booking,
            contact=contact,
            text=f"Your appointment was moved to {when}.",
        )
        await _bump_ics_sequence(db, booking)
        await _send_confirmation_email(
            db, booking=booking, contact=contact, meet_link=meet_link, kind="rescheduled"
        )
    return booking


async def cancel_booking(
    db: AsyncSession,
    *,
    booking: Booking,
    contact: Contact | None,
    notify: bool = True,
    presented_token: str | None,
) -> Booking:
    if presented_token is not None:
        booking = await _lock_and_revalidate_presented_token(
            db, booking, presented_token, column="cancel"
        )
    booking.status = "cancelled"
    booking.reschedule_token = None
    booking.cancel_token = None
    await db.flush()
    try:
        await cancel_scheduled_by_key(
            db, org_id=booking.org_id, dedupe_key=f"appt:{booking.id}", prefix=True
        )
    except Exception as exc:
        logger.warning("booking.cancel.cascade %s", type(exc).__name__)
    try:
        await _delete_meet_for_booking(db, booking=booking)
    except Exception as exc:
        logger.warning("booking.cancel.meet %s", type(exc).__name__)
        await _record_sync_failure(db, booking=booking, operation="cancel", code="provider_error")
    try:
        await _delete_synced_event(db, booking=booking)
    except Exception as exc:
        logger.warning("booking.cancel.sync %s", type(exc).__name__)
        await _record_sync_failure(db, booking=booking, operation="cancel", code="provider_error")
    await record(
        db,
        org_id=booking.org_id,
        contact_id=booking.contact_id,
        kind="appointment",
        body=booking.title,
        actor="system",
        meta=await _appointment_activity_meta(booking, contact=contact, status="cancelled"),
    )
    await emit_event(
        db,
        org_id=booking.org_id,
        event="appointment_canceled",
        data={
            "contact_id": str(booking.contact_id) if booking.contact_id else None,
            "uid": str(booking.id),
            "title": booking.title,
            "start": booking.start_utc.isoformat(),
            "end": booking.end_utc.isoformat(),
            "tz": booking.timezone,
        },
    )
    if notify:
        await _send_confirmation_sms(
            db,
            booking=booking,
            contact=contact,
            text=f"Your appointment for {booking.title} was cancelled.",
        )
        await _bump_ics_sequence(db, booking)
        await _send_confirmation_email(
            db,
            booking=booking,
            contact=contact,
            meet_link=(booking.meta or {}).get("meet_link"),
            kind="cancelled",
        )
    return booking


_STATUS_EVENT = {"no_show": "appointment_no_show", "showed": "appointment_showed"}


async def set_booking_status(
    db: AsyncSession, *, booking: Booking, status: str, contact: Contact | None, emit: bool = True
) -> Booking:
    booking.status = status
    now = datetime.now(timezone.utc)
    if status == "showed" and booking.showed_at is None:
        booking.showed_at = now
    elif status == "no_show" and booking.no_show_at is None:
        booking.no_show_at = now
    elif status == "cancelled" and booking.closed_at is None:
        booking.closed_at = now
    await db.flush()
    await record(
        db,
        org_id=booking.org_id,
        contact_id=booking.contact_id,
        kind="appointment",
        body=booking.title,
        actor="system",
        meta=await _appointment_activity_meta(booking, contact=contact, status=status),
    )
    if status == "showed":
        from src.services.outcome_tracking import assign_owner_on_booking

        await assign_owner_on_booking(db, booking=booking)
    event = _STATUS_EVENT.get(status)
    if event and emit:
        await emit_event(
            db,
            org_id=booking.org_id,
            event=event,
            data={
                "contact_id": str(booking.contact_id) if booking.contact_id else None,
                "uid": str(booking.id),
                "title": booking.title,
                "start": booking.start_utc.isoformat(),
                "end": booking.end_utc.isoformat(),
                "tz": booking.timezone,
            },
        )
    return booking


def norm_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join((c for c in raw if c.isdigit() or c == "+"))
    if digits and (not digits.startswith("+")) and (len(digits) == 10):
        digits = "+1" + digits
    return digits or None


async def resolve_or_create_contact(
    db: AsyncSession, *, org_id: uuid.UUID, name: str | None, email: str | None, phone: str | None
) -> Contact | None:
    email = (email or "").strip().lower() or None
    phone = norm_phone(phone)
    if not email and (not phone):
        return None
    conds = []
    if phone:
        conds.append(and_(Contact.org_id == org_id, Contact.phone == phone))
    if email:
        conds.append(and_(Contact.org_id == org_id, Contact.email == email))
    existing = (
        (await db.execute(select(Contact).where(or_(*conds)).order_by(Contact.created_at.desc())))
        .scalars()
        .first()
    )
    if existing is not None:
        return existing
    parts = (name or "").split(" ", 1)
    contact = Contact(
        org_id=org_id,
        first_name=parts[0] or None,
        last_name=(parts[1] if len(parts) > 1 else None) or None,
        email=email,
        phone=phone,
        source="native-booking",
        created_by="system",
        updated_by="system",
    )
    db.add(contact)
    await db.flush()
    return contact
