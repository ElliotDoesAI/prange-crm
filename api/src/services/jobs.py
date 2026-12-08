from __future__ import annotations
import calendar as _calendar
import http.client
import json
from urllib.parse import urlencode, urlsplit
from src.core.config import settings
import logging
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.lean_fsm import Job, JobVisit

logger = logging.getLogger(__name__)
UTC = timezone.utc
RECUR_FREQS = ("weekly", "biweekly", "monthly")
DEFAULT_HORIZON_DAYS = 56
MAX_OCCURRENCES = 60


def _add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    last_day = _calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def expand_recurrence(
    *, start: datetime, spec: dict | None, horizon_days: int = DEFAULT_HORIZON_DAYS
) -> list[datetime]:
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    freq = ((spec or {}).get("freq") or "").lower()
    if not spec or freq not in RECUR_FREQS:
        return [start]
    count = spec.get("count")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    if count is not None:
        count = max(1, min(count, MAX_OCCURRENCES))
    horizon_end = start + timedelta(days=max(horizon_days, 0))
    step_days = {"weekly": 7, "biweekly": 14}.get(freq)
    out: list[datetime] = []
    if step_days is not None:
        i = 0
        while True:
            occ = start + timedelta(days=step_days * i)
            if count is not None:
                if i >= count:
                    break
            elif occ > horizon_end:
                break
            out.append(occ)
            i += 1
            if len(out) >= MAX_OCCURRENCES:
                break
    else:
        i = 0
        while True:
            occ_date = _add_months(start.date(), i)
            occ = datetime.combine(occ_date, start.timetz())
            if count is not None:
                if i >= count:
                    break
            elif occ > horizon_end:
                break
            out.append(occ)
            i += 1
            if len(out) >= MAX_OCCURRENCES:
                break
    return out or [start]


def occurrence_key_for(start: datetime) -> str:
    return start.astimezone(UTC).strftime("%Y%m%dT%H%M")


MAX_ROUTE_STOPS = 40
MAX_TWO_OPT_PASSES = 40
EARTH_RADIUS_KM = 6371.0088
Point = tuple[float, float]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    rlat1, rlat2 = (math.radians(lat1), math.radians(lat2))
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))


def route_distance_km(order: list[int], points: list[Point]) -> float:
    total = 0.0
    for a, b in zip(order, order[1:]):
        total += haversine_km(points[a][0], points[a][1], points[b][0], points[b][1])
    return total


def _nearest_neighbor(points: list[Point], start: int = 0) -> list[int]:
    n = len(points)
    unvisited = set(range(n))
    order = [start]
    unvisited.discard(start)
    cur = start
    while unvisited:
        nxt = min(
            unvisited,
            key=lambda j: haversine_km(points[cur][0], points[cur][1], points[j][0], points[j][1]),
        )
        order.append(nxt)
        unvisited.discard(nxt)
        cur = nxt
    return order


def _two_opt(order: list[int], points: list[Point]) -> list[int]:
    best = order[:]
    n = len(best)
    best_d = route_distance_km(best, points)
    passes = 0
    improved = True
    while improved and passes < MAX_TWO_OPT_PASSES:
        improved = False
        passes += 1
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                cand_d = route_distance_km(candidate, points)
                if cand_d < best_d - 1e-09:
                    best, best_d = (candidate, cand_d)
                    improved = True
    return best


def optimize_order(points: list[Point], start: int = 0) -> list[int]:
    n = len(points)
    if n <= 2:
        return list(range(n))
    seed = _nearest_neighbor(points, start=start)
    if n > MAX_ROUTE_STOPS:
        return seed
    return _two_opt(seed, points)


def optimize_route(points: list[Point], start: int = 0) -> dict:
    n = len(points)
    naive_order = list(range(n))
    naive_km = route_distance_km(naive_order, points)
    if n <= 2:
        return {
            "order": naive_order,
            "distance_km": naive_km,
            "naive_distance_km": naive_km,
            "improved": False,
        }
    opt_order = optimize_order(points, start=start)
    opt_km = route_distance_km(opt_order, points)
    if opt_km < naive_km - 1e-09:
        return {
            "order": opt_order,
            "distance_km": opt_km,
            "naive_distance_km": naive_km,
            "improved": True,
        }
    return {
        "order": naive_order,
        "distance_km": naive_km,
        "naive_distance_km": naive_km,
        "improved": False,
    }


def _coords_of(meta: dict | None) -> Point | None:
    if not isinstance(meta, dict):
        return None
    geo = meta.get("geo")
    if not isinstance(geo, dict):
        geo = meta
    lat, lng = (geo.get("lat"), geo.get("lng"))
    try:
        if lat is None or lng is None:
            return None
        latf, lngf = (float(lat), float(lng))
    except (TypeError, ValueError):
        return None
    if not (-90.0 <= latf <= 90.0 and -180.0 <= lngf <= 180.0):
        return None
    return (latf, lngf)


async def visit_conflict(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    member_id: uuid.UUID | None,
    start: datetime,
    end: datetime,
    exclude_visit_id: uuid.UUID | None = None,
) -> bool:
    if member_id is None:
        return False
    conds = [
        JobVisit.org_id == org_id,
        JobVisit.assigned_member_user_id == member_id,
        JobVisit.status.in_(("scheduled", "in_progress")),
        JobVisit.start_utc < end.astimezone(UTC),
        JobVisit.end_utc > start.astimezone(UTC),
    ]
    if exclude_visit_id is not None:
        conds.append(JobVisit.id != exclude_visit_id)
    existing = (await db.execute(select(JobVisit.id).where(and_(*conds)))).first()
    return existing is not None


async def materialize_visits(
    db: AsyncSession,
    *,
    job: Job,
    start: datetime,
    duration_min: int,
    member_id: uuid.UUID | None,
    timezone_name: str = "UTC",
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    skip_conflicts: bool = True,
) -> dict:
    starts = expand_recurrence(start=start, spec=job.recurrence, horizon_days=horizon_days)
    existing_keys = {
        k
        for (k,) in (
            await db.execute(select(JobVisit.occurrence_key).where(JobVisit.job_id == job.id))
        ).all()
        if k is not None
    }
    created = 0
    skipped_existing = 0
    skipped_conflict = 0
    visit_ids: list[str] = []
    for occ in starts:
        key = occurrence_key_for(occ)
        if key in existing_keys:
            skipped_existing += 1
            continue
        occ_end = occ + timedelta(minutes=max(duration_min, 1))
        if skip_conflicts and await visit_conflict(
            db, org_id=job.org_id, member_id=member_id, start=occ, end=occ_end
        ):
            skipped_conflict += 1
            continue
        visit = JobVisit(
            org_id=job.org_id,
            job_id=job.id,
            assigned_member_user_id=member_id,
            title=job.title,
            status="scheduled",
            start_utc=occ.astimezone(UTC),
            end_utc=occ_end.astimezone(UTC),
            timezone=timezone_name,
            occurrence_key=key,
        )
        db.add(visit)
        await db.flush()
        existing_keys.add(key)
        visit_ids.append(str(visit.id))
        created += 1
    return {
        "created": created,
        "skipped_existing": skipped_existing,
        "skipped_conflict": skipped_conflict,
        "visit_ids": visit_ids,
    }


def _order_member_visits(visits: list[dict], coords: list[Point | None]) -> dict:
    n = len(visits)
    have_all = n >= 2 and all((c is not None for c in coords))
    if not have_all:
        for i, v in enumerate(visits):
            v["seq"] = i + 1
            c = coords[i]
            v["lat"], v["lng"] = (c[0], c[1]) if c else (None, None)
            v["leg_km"] = None
        return {
            "visits": visits,
            "route_distance_km": None,
            "naive_distance_km": None,
            "optimized": False,
        }
    points: list[Point] = [c for c in coords if c is not None]
    result = optimize_route(points)
    order = result["order"]
    ordered: list[dict] = []
    prev: Point | None = None
    for seq, idx in enumerate(order, start=1):
        v = visits[idx]
        c = points[idx]
        v["seq"] = seq
        v["lat"], v["lng"] = (c[0], c[1])
        v["leg_km"] = 0.0 if prev is None else round(haversine_km(prev[0], prev[1], c[0], c[1]), 3)
        prev = c
        ordered.append(v)
    return {
        "visits": ordered,
        "route_distance_km": round(result["distance_km"], 3),
        "naive_distance_km": round(result["naive_distance_km"], 3),
        "optimized": bool(result["improved"]),
    }


async def dispatch_by_member(db: AsyncSession, *, org_id: uuid.UUID, day: date) -> dict:
    day_start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    rows = (
        (
            await db.execute(
                select(JobVisit)
                .where(
                    JobVisit.org_id == org_id,
                    JobVisit.start_utc >= day_start,
                    JobVisit.start_utc < day_end,
                    JobVisit.status.in_(("scheduled", "in_progress", "done")),
                )
                .order_by(JobVisit.start_utc)
            )
        )
        .scalars()
        .all()
    )
    grouped: dict[str | None, list[dict]] = {}
    coords_by_member: dict[str | None, list[Point | None]] = {}
    for v in rows:
        mkey = str(v.assigned_member_user_id) if v.assigned_member_user_id else None
        grouped.setdefault(mkey, []).append(
            {
                "id": str(v.id),
                "job_id": str(v.job_id),
                "title": v.title,
                "status": v.status,
                "start": v.start_utc.astimezone(UTC).isoformat(),
                "end": v.end_utc.astimezone(UTC).isoformat(),
                "timezone": v.timezone,
            }
        )
        coords_by_member.setdefault(mkey, []).append(_coords_of(v.meta))
    members = []
    for mkey, visits in sorted(grouped.items(), key=lambda kv: (kv[0] is None, kv[0] or "")):
        routed = _order_member_visits(visits, coords_by_member[mkey])
        members.append(
            {
                "member_user_id": mkey,
                "visits": routed["visits"],
                "route_distance_km": routed["route_distance_km"],
                "naive_distance_km": routed["naive_distance_km"],
                "optimized": routed["optimized"],
            }
        )
    return {"date": day.isoformat(), "members": members}


def geocode_address(address: str) -> Point | None:
    endpoint = settings.dispatch_geocoder_url.strip()
    if not endpoint or not address or not address.strip():
        return None
    try:
        url = urlsplit(endpoint)
        if url.scheme not in ("https", "http") or not url.hostname or url.username or url.password:
            return None
        connection = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        query = urlencode({"q": address.strip(), "format": "json", "limit": 1})
        target = (url.path or "/") + "?" + (url.query + "&" if url.query else "") + query
        # This client does not log request URLs or follow redirects with the address.
        client = connection(url.hostname, url.port, timeout=8)
        try:
            client.request("GET", target, headers={"Accept": "application/json", "User-Agent": "CRM dispatch"})
            response = client.getresponse()
            if response.status != 200:
                logger.info("dispatch.geocode_failed status=%s", response.status)
                return None
            records = json.loads(response.read(65536))
        finally:
            client.close()
        if records:
            return _coords_of({"geo": {"lat": records[0]["lat"], "lng": records[0]["lon"]}})
    except (ValueError, TypeError, KeyError, IndexError, OSError, http.client.HTTPException):
        logger.info("dispatch.geocode_failed")
    return None


async def optimize_dispatch(db: AsyncSession, *, org_id: uuid.UUID, day: date) -> dict:
    day_start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    visits = (
        (
            await db.execute(
                select(JobVisit).where(
                    JobVisit.org_id == org_id,
                    JobVisit.start_utc >= day_start,
                    JobVisit.start_utc < day_end,
                    JobVisit.status.in_(("scheduled", "in_progress", "done")),
                )
            )
        )
        .scalars()
        .all()
    )
    pending = [v for v in visits if _coords_of(v.meta) is None]
    job_ids = {v.job_id for v in pending}
    geocoded = 0
    if job_ids:
        jobs = (await db.execute(select(Job).where(Job.id.in_(job_ids)))).scalars().all()
        jobs_by_id = {j.id: j for j in jobs}
        for v in pending:
            job = jobs_by_id.get(v.job_id)
            if job is None or not job.address:
                continue
            coord = _job_coord_cached(job)
            if coord is None:
                continue
            meta = dict(v.meta or {})
            meta["geo"] = {"lat": coord[0], "lng": coord[1], "source": "configured_geocoder"}
            v.meta = meta
            geocoded += 1
        await db.flush()
    feed = await dispatch_by_member(db, org_id=org_id, day=day)
    feed["geocoded"] = geocoded
    feed["stops_missing_coords"] = sum((1 for v in visits if _coords_of(v.meta) is None))
    return feed


def _job_coord_cached(job: Job) -> Point | None:
    meta = dict(job.meta or {})
    geo = meta.get("geo") if isinstance(meta.get("geo"), dict) else None
    if geo and geo.get("address") == job.address:
        return _coords_of(meta)
    coord = geocode_address(job.address or "")
    if coord is None:
        return None
    meta["geo"] = {"lat": coord[0], "lng": coord[1], "address": job.address, "source": "configured_geocoder"}
    job.meta = meta
    return coord
