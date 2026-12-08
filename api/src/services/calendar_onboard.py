from __future__ import annotations
import logging
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.organization import OrgMember
from src.core.models.scheduling import AvailabilitySchedule, Calendar, CalendarMember, EventType
from src.integrations import google_mail

logger = logging.getLogger(__name__)
TIERS = ("appointment", "quote")
_DEFAULT_OPEN_MIN = 9 * 60
_DEFAULT_CLOSE_MIN = 17 * 60
_DEFAULT_WEEKDAYS = (0, 1, 2, 3, 4)
_APPT_DURATION_MIN = 30
_APPT_MIN_NOTICE_MIN = 60
_APPT_PRE_BUFFER_MIN = 0
_APPT_POST_BUFFER_MIN = 10
_APPT_BOOKING_RANGE_DAYS = 30
_QUOTE_DURATION_MIN = 120
_QUOTE_INTERVAL_MIN = 120
_QUOTE_MIN_NOTICE_MIN = 120
_QUOTE_BOOKING_RANGE_DAYS = 30
_QUOTE_DEFAULT_VISITS_PER_DAY = 4


def _default_weekly(open_min: int, close_min: int) -> list[dict]:
    return [
        {"weekday": wd, "open_minute": open_min, "close_minute": close_min}
        for wd in _DEFAULT_WEEKDAYS
    ]


def _normalize_business_hours(business_hours: list | None) -> list[dict]:
    out: list[dict] = []
    for w in business_hours or []:
        try:
            wd = int(w["weekday"])
            open_min = int(w["open_minute"])
            close_min = int(w["close_minute"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= wd <= 6 or not 0 <= open_min < close_min <= 1440:
            continue
        out.append({"weekday": wd, "open_minute": open_min, "close_minute": close_min})
    if out:
        return out
    return _default_weekly(_DEFAULT_OPEN_MIN, _DEFAULT_CLOSE_MIN)


async def _resolve_staff(
    db: AsyncSession, *, org_id: uuid.UUID, staff_user_ids: list[uuid.UUID] | None
) -> list[uuid.UUID]:
    if staff_user_ids:
        seen: list[uuid.UUID] = []
        for uid in staff_user_ids:
            if uid not in seen:
                seen.append(uid)
        return seen
    rows = (
        (
            await db.execute(
                select(OrgMember.user_id)
                .where(OrgMember.org_id == org_id)
                .order_by(OrgMember.role != "owner", OrgMember.created_at)
            )
        )
        .scalars()
        .all()
    )
    out: list[uuid.UUID] = []
    for uid in rows:
        if uid not in out:
            out.append(uid)
    return out


def _calendar_connect_url(org_id: uuid.UUID) -> str | None:
    if not (
        settings.google_oauth_client_id
        or getattr(settings, "google_calendar_oauth_client_id", None)
    ):
        return None
    base = (settings.public_base_url or "").rstrip("/")
    if not base:
        return None
    return f"{base}/api/v1/calendar-connect/url"


async def provision_booking_ready(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    tier: str,
    staff_user_ids: list[uuid.UUID] | None = None,
    business_hours: list | None = None,
    timezone_name: str = "UTC",
    estimate_visits_per_day: int | None = None,
    event_label: str | None = None,
) -> dict:
    tier = (tier or "").strip().lower()
    if tier not in TIERS:
        raise ValueError("invalid_tier")
    existing_cal = (
        await db.execute(
            select(Calendar).where(Calendar.org_id == org_id).order_by(Calendar.created_at).limit(1)
        )
    ).scalar_one_or_none()
    if existing_cal is not None:
        et = (
            await db.execute(
                select(EventType)
                .where(EventType.calendar_id == existing_cal.id)
                .order_by(EventType.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        member_count = len(
            (
                await db.execute(
                    select(CalendarMember.id).where(CalendarMember.calendar_id == existing_cal.id)
                )
            )
            .scalars()
            .all()
        )
        return {
            "created": False,
            "tier": tier,
            "calendar_id": str(existing_cal.id),
            "calendar_slug": existing_cal.slug,
            "event_type_id": str(et.id) if et else None,
            "event_type_slug": et.slug if et else None,
            "member_count": member_count,
            "public_booking_path": f"/book/{existing_cal.slug}/{et.slug}"
            if et
            else f"/book/{existing_cal.slug}",
            "connect_url": _calendar_connect_url(org_id) if tier == "appointment" else None,
        }
    staff = await _resolve_staff(db, org_id=org_id, staff_user_ids=staff_user_ids)
    weekly = _normalize_business_hours(business_hours)
    tz = (timezone_name or "UTC").strip() or "UTC"
    if tier == "appointment":
        cal_name = "Appointments"
        cal_slug_base = "appointments"
        et_name = (event_label or "Discovery Call").strip() or "Discovery Call"
        et_slug_base = "discovery-call"
    else:
        cal_name = "Estimate Visits"
        cal_slug_base = "estimate-visits"
        et_name = (event_label or "Estimate Visit").strip() or "Estimate Visit"
        et_slug_base = "estimate-visit"
    cal = Calendar(
        org_id=org_id,
        name=cal_name,
        description=None,
        slug=await _unique_calendar_slug(db, org_id, cal_slug_base),
        calendar_type="round_robin",
        rr_strategy="availability",
        auto_confirm=True,
        is_active=True,
        meta={"booking_ready_tier": tier},
    )
    db.add(cal)
    await db.flush()
    if tier == "appointment":
        et = EventType(
            org_id=org_id,
            calendar_id=cal.id,
            name=et_name,
            slug=await _unique_event_type_slug(db, org_id, et_slug_base),
            description=None,
            duration_min=_APPT_DURATION_MIN,
            slot_interval_min=_APPT_DURATION_MIN,
            pre_buffer_min=_APPT_PRE_BUFFER_MIN,
            post_buffer_min=_APPT_POST_BUFFER_MIN,
            min_notice_min=_APPT_MIN_NOTICE_MIN,
            booking_range_days=_APPT_BOOKING_RANGE_DAYS,
            per_slot_cap=1,
            per_day_cap=None,
            location_config={"type": "google_meet"},
            is_active=True,
        )
    else:
        per_day = int(estimate_visits_per_day or _QUOTE_DEFAULT_VISITS_PER_DAY)
        per_day = max(1, min(per_day, 1000))
        et = EventType(
            org_id=org_id,
            calendar_id=cal.id,
            name=et_name,
            slug=await _unique_event_type_slug(db, org_id, et_slug_base),
            description=None,
            duration_min=_QUOTE_DURATION_MIN,
            slot_interval_min=_QUOTE_INTERVAL_MIN,
            pre_buffer_min=0,
            post_buffer_min=0,
            min_notice_min=_QUOTE_MIN_NOTICE_MIN,
            booking_range_days=_QUOTE_BOOKING_RANGE_DAYS,
            per_slot_cap=1,
            per_day_cap=per_day,
            location_config={"type": "in_person"},
            is_active=True,
        )
    db.add(et)
    await db.flush()
    for idx, uid in enumerate(staff):
        db.add(
            CalendarMember(
                org_id=org_id,
                calendar_id=cal.id,
                member_user_id=uid,
                priority=0.5,
                is_primary=idx == 0,
                timezone=tz,
            )
        )
    db.add(
        AvailabilitySchedule(
            org_id=org_id,
            calendar_id=cal.id,
            member_user_id=None,
            timezone=tz,
            weekly=weekly,
            overrides=[],
        )
    )
    await db.flush()
    logger.info(
        "calendar_onboard.provisioned org=%s tier=%s cal=%s et=%s members=%d",
        org_id,
        tier,
        cal.id,
        et.id,
        len(staff),
    )
    return {
        "created": True,
        "tier": tier,
        "calendar_id": str(cal.id),
        "calendar_slug": cal.slug,
        "event_type_id": str(et.id),
        "event_type_slug": et.slug,
        "member_count": len(staff),
        "public_booking_path": f"/book/{cal.slug}/{et.slug}",
        "connect_url": _calendar_connect_url(org_id) if tier == "appointment" else None,
    }


async def _unique_calendar_slug(db: AsyncSession, org_id: uuid.UUID, base: str) -> str:
    return await _unique_slug(db, org_id, base, Calendar.slug, None)


async def _unique_event_type_slug(db: AsyncSession, org_id: uuid.UUID, base: str) -> str:
    return await _unique_slug(db, org_id, base, EventType.slug, EventType.org_id)


async def _unique_slug(db: AsyncSession, org_id: uuid.UUID, base: str, slug_col, org_col) -> str:
    base = (base or "cal").strip("-") or "cal"
    candidate = base
    n = 1
    while True:
        conds = [slug_col == candidate]
        if org_col is not None:
            conds.insert(0, org_col == org_id)
        exists = (await db.execute(select(slug_col).where(*conds).limit(1))).first()
        if exists is None:
            return candidate
        n += 1
        candidate = f"{base}-{n}"
