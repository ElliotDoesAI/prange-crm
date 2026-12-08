from __future__ import annotations
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.beachhead import Funnel, FunnelEvent, FunnelSession, FunnelStep


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=max(1, int(days or 30)))


def _rate(num: int, den: int) -> float:
    return round(num / den, 4) if den else 0.0


async def funnel_metrics(
    db: AsyncSession, *, org_id: uuid.UUID, funnel: Funnel, steps: list[FunnelStep], days: int = 30
) -> dict:
    since = _since(days)
    preview_ids = select(FunnelSession.id).where(
        FunnelSession.org_id == org_id,
        FunnelSession.funnel_id == funnel.id,
        FunnelSession.meta.contains({"preview": True}),
    )
    base = (
        FunnelEvent.org_id == org_id,
        FunnelEvent.funnel_id == funnel.id,
        FunnelEvent.created_at >= since,
        or_(FunnelEvent.session_id.is_(None), ~FunnelEvent.session_id.in_(preview_ids)),
    )
    rows = (
        await db.execute(
            select(FunnelEvent.step_id, FunnelEvent.kind, func.count(FunnelEvent.id))
            .where(*base)
            .group_by(FunnelEvent.step_id, FunnelEvent.kind)
        )
    ).all()
    counts: dict[tuple[str, str], int] = {}
    kind_totals: dict[str, int] = {}
    for step_id, kind, n in rows:
        n = int(n or 0)
        if step_id is not None:
            counts[str(step_id), kind] = n
        kind_totals[kind] = kind_totals.get(kind, 0) + n
    ordered = sorted(steps, key=lambda s: (s.order_index, str(s.id)))
    view_counts = [counts.get((str(s.id), "view"), 0) for s in ordered]
    completes = kind_totals.get("complete", 0)
    per_step: list[dict] = []
    for i, s in enumerate(ordered):
        views = view_counts[i]
        answers = counts.get((str(s.id), "answer"), 0)
        nxt = view_counts[i + 1] if i + 1 < len(ordered) else completes
        drop = max(0, views - nxt)
        per_step.append(
            {
                "step_id": str(s.id),
                "order_index": s.order_index,
                "kind": s.kind,
                "views": views,
                "answers": answers,
                "drop_off": drop,
                "drop_off_rate": _rate(drop, views),
            }
        )
    sessions = int(
        await db.scalar(
            select(func.count(func.distinct(FunnelEvent.session_id))).where(
                *base, FunnelEvent.session_id.is_not(None)
            )
        )
        or 0
    )
    captures = kind_totals.get("capture", 0)
    bookings = kind_totals.get("booking", 0)
    views_total = sum(view_counts)
    day_rows = (
        await db.execute(
            select(
                func.date(FunnelEvent.created_at).label("d"),
                FunnelEvent.kind,
                func.count(FunnelEvent.id),
            )
            .where(*base)
            .group_by("d", FunnelEvent.kind)
            .order_by("d")
        )
    ).all()
    day_map: dict[str, dict] = {}
    for d, kind, n in day_rows:
        key = d.isoformat() if hasattr(d, "isoformat") else str(d)
        slot = day_map.setdefault(key, {"date": key, "views": 0, "captures": 0, "completes": 0})
        if kind == "view":
            slot["views"] += int(n or 0)
        elif kind == "capture":
            slot["captures"] += int(n or 0)
        elif kind == "complete":
            slot["completes"] += int(n or 0)
    day_series = [day_map[k] for k in sorted(day_map)]
    dev_rows = (
        await db.execute(
            select(FunnelEvent.device, func.count(func.distinct(FunnelEvent.session_id)))
            .where(*base, FunnelEvent.kind == "view")
            .group_by(FunnelEvent.device)
        )
    ).all()
    device_split = {dev or "unknown": int(n or 0) for dev, n in dev_rows}
    return {
        "funnel_id": str(funnel.id),
        "days": int(days or 30),
        "totals": {
            "sessions": sessions,
            "views": views_total,
            "captures": captures,
            "completes": completes,
            "bookings": bookings,
            "capture_rate": _rate(captures, sessions),
            "completion_rate": _rate(completes, sessions),
        },
        "per_step": per_step,
        "day_series": day_series,
        "device_split": device_split,
    }


async def metrics_summary(db: AsyncSession, *, org_id: uuid.UUID, days: int = 30) -> list[dict]:
    since = _since(days)
    preview_ids = select(FunnelSession.id).where(
        FunnelSession.org_id == org_id, FunnelSession.meta.contains({"preview": True})
    )
    not_preview_event = or_(
        FunnelEvent.session_id.is_(None), ~FunnelEvent.session_id.in_(preview_ids)
    )
    funnels = (
        (
            await db.execute(
                select(Funnel).where(Funnel.org_id == org_id).order_by(Funnel.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    rows = (
        await db.execute(
            select(FunnelEvent.funnel_id, FunnelEvent.kind, func.count(FunnelEvent.id))
            .where(FunnelEvent.org_id == org_id, FunnelEvent.created_at >= since, not_preview_event)
            .group_by(FunnelEvent.funnel_id, FunnelEvent.kind)
        )
    ).all()
    by_funnel: dict[str, dict[str, int]] = {}
    for fid, kind, n in rows:
        by_funnel.setdefault(str(fid), {})[kind] = int(n or 0)
    sess_rows = (
        await db.execute(
            select(FunnelEvent.funnel_id, func.count(func.distinct(FunnelEvent.session_id)))
            .where(
                FunnelEvent.org_id == org_id,
                FunnelEvent.created_at >= since,
                FunnelEvent.session_id.is_not(None),
                ~FunnelEvent.session_id.in_(preview_ids),
            )
            .group_by(FunnelEvent.funnel_id)
        )
    ).all()
    sess_map = {str(fid): int(n or 0) for fid, n in sess_rows}
    out: list[dict] = []
    for f in funnels:
        k = by_funnel.get(str(f.id), {})
        sessions = sess_map.get(str(f.id), 0)
        captures = k.get("capture", 0)
        completes = k.get("complete", 0)
        out.append(
            {
                "funnel_id": str(f.id),
                "slug": f.slug,
                "name": f.name,
                "status": f.status,
                "sessions": sessions,
                "views": k.get("view", 0),
                "captures": captures,
                "completes": completes,
                "capture_rate": _rate(captures, sessions),
            }
        )
    return out
