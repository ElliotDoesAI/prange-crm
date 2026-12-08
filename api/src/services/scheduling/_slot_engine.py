from __future__ import annotations
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
CALENDAR_TYPES = ("round_robin", "collective", "class", "personal", "event")
RR_OPTIMIZE_AVAILABILITY = "availability"
RR_OPTIMIZE_EQUAL = "equal_distribution"


@dataclass(frozen=True)
class Window:
    weekday: int
    open_minute: int
    close_minute: int


@dataclass(frozen=True)
class DateOverride:
    on_date: date
    windows: tuple[tuple[int, int], ...] = ()


@dataclass
class MemberAvailability:
    member_id: uuid.UUID
    tz: str = "UTC"
    windows: list[Window] = field(default_factory=list)
    overrides: list[DateOverride] = field(default_factory=list)
    busy: list[tuple[datetime, datetime]] = field(default_factory=list)
    priority: float = 0.5
    is_primary: bool = False
    booking_count: int = 0
    last_booked_at: datetime | None = None


@dataclass
class EventTypeSpec:
    duration_min: int = 30
    slot_interval_min: int = 30
    pre_buffer_min: int = 0
    post_buffer_min: int = 0
    min_notice_min: int = 0
    booking_range_days: int = 30
    per_slot_cap: int = 1
    per_day_cap: int | None = None
    calendar_type: str = "personal"
    rr_strategy: str = RR_OPTIMIZE_AVAILABILITY


@dataclass
class ResourceAvailability:
    resource_id: uuid.UUID
    quantity: int = 1
    busy: list[tuple[datetime, datetime]] = field(default_factory=list)


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    seats_remaining: int
    member_ids: tuple[uuid.UUID, ...]


def _windows_for_date(avail: MemberAvailability, on: date) -> list[tuple[int, int]]:
    for ov in avail.overrides:
        if ov.on_date == on:
            return list(ov.windows)
    wd = on.weekday()
    return [(w.open_minute, w.close_minute) for w in avail.windows if w.weekday == wd]


def _local_minute_to_utc(on: date, minute: int, zone: ZoneInfo) -> datetime:
    h, m = divmod(minute, 60)
    if h >= 24:
        base = datetime.combine(on, time(0, 0), tzinfo=zone) + timedelta(hours=h, minutes=m)
    else:
        base = datetime.combine(on, time(h, m), tzinfo=zone)
    return base.astimezone(UTC)


def _expand_busy(
    busy: list[tuple[datetime, datetime]], pre_min: int, post_min: int
) -> list[tuple[datetime, datetime]]:
    pre = timedelta(minutes=pre_min)
    post = timedelta(minutes=post_min)
    out = []
    for s, e in busy:
        out.append((s - post, e + pre))
    return out


def _overlaps(
    a_start: datetime, a_end: datetime, intervals: list[tuple[datetime, datetime]]
) -> bool:
    for s, e in intervals:
        if a_start < e and s < a_end:
            return True
    return False


def _busy_units_at(
    start: datetime, end: datetime, intervals: list[tuple[datetime, datetime]]
) -> int:
    return sum((1 for s, e in intervals if start < e and s < end))


def resource_free(
    *, start: datetime, end: datetime, required: int, resource: ResourceAvailability
) -> bool:
    if required <= 0:
        return True
    free = resource.quantity - _busy_units_at(start, end, resource.busy)
    return free >= required


def slot_resources_free(
    *,
    start: datetime,
    end: datetime,
    required_resources: dict[uuid.UUID, int] | None,
    resources: dict[uuid.UUID, ResourceAvailability] | None,
) -> bool:
    if not required_resources:
        return True
    res_map = resources or {}
    for res_id, need in required_resources.items():
        res = res_map.get(res_id)
        if res is None:
            res = ResourceAvailability(resource_id=res_id, quantity=0, busy=[])
        if not resource_free(start=start, end=end, required=need, resource=res):
            return False
    return True


def _member_candidate_starts(
    avail: MemberAvailability, spec: EventTypeSpec, on: date
) -> list[datetime]:
    zone = ZoneInfo(avail.tz)
    windows = _windows_for_date(avail, on)
    if not windows:
        return []
    expanded_busy = _expand_busy(avail.busy, spec.pre_buffer_min, spec.post_buffer_min)
    duration = timedelta(minutes=spec.duration_min)
    step = max(spec.slot_interval_min, 1)
    starts: list[datetime] = []
    for open_min, close_min in windows:
        cur = open_min
        while cur + spec.duration_min <= close_min:
            start_utc = _local_minute_to_utc(on, cur, zone)
            end_utc = start_utc + duration
            local_back = start_utc.astimezone(zone)
            if local_back.hour * 60 + local_back.minute != cur % (24 * 60):
                cur += step
                continue
            if not _overlaps(start_utc, end_utc, expanded_busy):
                starts.append(start_utc)
            cur += step
    return starts


def compute_slots(
    *,
    spec: EventTypeSpec,
    members: list[MemberAvailability],
    range_start: date,
    range_end: date,
    now: datetime,
    bookings_per_day: dict[date, int] | None = None,
    resources: dict[uuid.UUID, ResourceAvailability] | None = None,
    required_resources: dict[uuid.UUID, int] | None = None,
) -> list[Slot]:
    if not members:
        return []
    bookings_per_day = bookings_per_day or {}
    earliest = now + timedelta(minutes=spec.min_notice_min)
    latest = now + timedelta(days=spec.booking_range_days)
    duration = timedelta(minutes=spec.duration_min)
    collective = spec.calendar_type == "collective"
    is_class = spec.calendar_type == "class"
    slots: list[Slot] = []
    day = range_start
    while day <= range_end:
        day_cap = spec.per_day_cap
        already = bookings_per_day.get(day, 0)
        if day_cap is not None and already >= day_cap:
            day += timedelta(days=1)
            continue
        day_budget = None if day_cap is None else max(day_cap - already, 0)
        if is_class:
            host = members[0]
            host_starts = set(_member_candidate_starts(host, spec, day))
            start_to_members = {s: (host.member_id,) for s in host_starts}
            ordered = sorted(host_starts)
        elif collective:
            per_member = [set(_member_candidate_starts(m, spec, day)) for m in members]
            common = set.intersection(*per_member) if per_member else set()
            start_to_members = {s: tuple((m.member_id for m in members)) for s in common}
            ordered = sorted(common)
        else:
            start_to_members = {}
            for m in members:
                for s in _member_candidate_starts(m, spec, day):
                    start_to_members.setdefault(s, [])
                    start_to_members[s].append(m.member_id)
            start_to_members = {s: tuple(v) for s, v in start_to_members.items()}
            ordered = sorted(start_to_members)
        emitted_today = 0
        for s in ordered:
            if s < earliest or s > latest:
                continue
            if day_budget is not None and emitted_today >= day_budget:
                break
            if required_resources and (
                not slot_resources_free(
                    start=s,
                    end=s + duration,
                    required_resources=required_resources,
                    resources=resources,
                )
            ):
                continue
            seats = spec.per_slot_cap if is_class else spec.per_slot_cap
            slots.append(
                Slot(
                    start=s, end=s + duration, seats_remaining=seats, member_ids=start_to_members[s]
                )
            )
            emitted_today += 1
        day += timedelta(days=1)
    return slots


def select_round_robin(
    candidates: list[MemberAvailability], *, strategy: str = RR_OPTIMIZE_AVAILABILITY
) -> MemberAvailability | None:
    if not candidates:
        return None

    def sort_key(m: MemberAvailability):
        last = m.last_booked_at or datetime.min.replace(tzinfo=UTC)
        if strategy == RR_OPTIMIZE_EQUAL:
            return (0 if m.is_primary else 1, m.booking_count, -m.priority, last, str(m.member_id))
        return (0 if m.is_primary else 1, -m.priority, last, m.booking_count, str(m.member_id))

    return sorted(candidates, key=sort_key)[0]


_MINUTES = {
    "mins": 1,
    "min": 1,
    "minutes": 1,
    "hours": 60,
    "hour": 60,
    "hrs": 60,
    "days": 60 * 24,
    "day": 60 * 24,
    "weeks": 60 * 24 * 7,
    "week": 60 * 24 * 7,
    "months": 60 * 24 * 30,
    "month": 60 * 24 * 30,
}


def to_minutes(value: int | float, unit: str) -> int:
    return int(round(value * _MINUTES.get((unit or "mins").lower(), 1)))


def to_days(value: int | float, unit: str) -> int:
    return max(1, int(round(to_minutes(value, unit) / (60 * 24))))
