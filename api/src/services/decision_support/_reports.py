from __future__ import annotations
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db_context
from src.core.models.finance import StripeInvoice
from src.core.models.activity import Activity
from src.core.models.crm import Contact, Conversation, Opportunity, Stage
from src.core.models.scheduling import Booking, Calendar
from src.core.scope import Scope
from src.services import reports
from src.services.org_clock import LOCAL_MIDNIGHT_SQL, timezone_from_settings
from src.services.team_chat import principal_user_id, resolve_user_identities

UTC = timezone.utc
_MAX_DAYS = 365


def _clamp_days(days: int) -> int:
    return max(1, min(int(days or 30), _MAX_DAYS))


def _window(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def dashboard_report(db: AsyncSession, org_id, days: int = 30) -> dict:
    days = _clamp_days(days)
    org_id = org_id
    start = _window(days)
    from src.core.models.crm import Pipeline

    funnel_pipeline_id = await db.scalar(
        select(Pipeline.id)
        .where(Pipeline.org_id == org_id)
        .order_by(Pipeline.is_default.desc(), Pipeline.created_at.asc(), Pipeline.id.asc())
        .limit(1)
    )

    async def _fetch_stages() -> list[dict]:
        stage_q = select(Stage.id, Stage.name, Stage.position).where(Stage.org_id == org_id)
        if funnel_pipeline_id is not None:
            stage_q = stage_q.where(Stage.pipeline_id == funnel_pipeline_id)
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (await s.execute(stage_q)).all()
        return [{"id": r.id, "name": r.name, "position": r.position} for r in rows]

    async def _fetch_opp_by_stage() -> list[dict]:
        opp_q = (
            select(
                Opportunity.stage_id,
                func.count().label("cnt"),
                func.coalesce(func.sum(Opportunity.value), 0).label("value"),
            )
            .where(Opportunity.org_id == org_id)
            .group_by(Opportunity.stage_id)
        )
        if funnel_pipeline_id is not None:
            opp_q = opp_q.where(Opportunity.pipeline_id == funnel_pipeline_id)
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (await s.execute(opp_q)).all()
        return [{"stage_id": r.stage_id, "count": r.cnt, "value": r.value} for r in rows]

    async def _fetch_open_value() -> float:
        async with get_db_context(rls_org_id=org_id) as s:
            val = await s.scalar(
                select(func.coalesce(func.sum(Opportunity.value), 0)).where(
                    Opportunity.org_id == org_id, Opportunity.status == "open"
                )
            )
        return float(val or 0)

    async def _fetch_opp_totals() -> dict:
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (
                await s.execute(
                    select(Opportunity.status, func.count().label("cnt"))
                    .where(Opportunity.org_id == org_id)
                    .group_by(Opportunity.status)
                )
            ).all()
        by_status = {st or "open": c for st, c in rows}
        return {
            "total": sum(by_status.values()),
            "won": sum((by_status.get(st, 0) for st in reports.WON_STATUSES)),
            "lost": sum((by_status.get(st, 0) for st in reports.LOST_STATUSES)),
        }

    async def _fetch_new_contacts() -> list[tuple]:
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (
                await s.execute(
                    select(func.date(Contact.created_at).label("day"), func.count().label("cnt"))
                    .where(Contact.org_id == org_id, Contact.created_at >= start)
                    .group_by(func.date(Contact.created_at))
                )
            ).all()
        return [(r.day, r.cnt) for r in rows]

    async def _fetch_new_leads() -> list[tuple]:
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (
                await s.execute(
                    select(func.date(Activity.created_at).label("day"), func.count().label("cnt"))
                    .where(
                        Activity.org_id == org_id,
                        Activity.kind == "lead_created",
                        Activity.created_at >= start,
                    )
                    .group_by(func.date(Activity.created_at))
                )
            ).all()
        return [(r.day, r.cnt) for r in rows]

    async def _fetch_activity_kinds() -> list[tuple]:
        async with get_db_context(rls_org_id=org_id) as s:
            rows = (
                await s.execute(
                    select(Activity.kind, func.count().label("cnt"))
                    .where(Activity.org_id == org_id, Activity.created_at >= start)
                    .group_by(Activity.kind)
                )
            ).all()
        return [(r.kind, r.cnt) for r in rows]

    (
        stages,
        opp_by_stage,
        opp_totals,
        new_contacts,
        new_leads,
        activity_kinds,
        open_value,
    ) = await asyncio.gather(
        _fetch_stages(),
        _fetch_opp_by_stage(),
        _fetch_opp_totals(),
        _fetch_new_contacts(),
        _fetch_new_leads(),
        _fetch_activity_kinds(),
        _fetch_open_value(),
    )
    return reports.build_dashboard(
        days=days,
        stages=stages,
        opp_by_stage=opp_by_stage,
        opp_totals=opp_totals,
        new_contacts=new_contacts,
        new_leads=new_leads,
        activity_kinds=activity_kinds,
        open_value=open_value,
    )


async def appointments_report(
    db: AsyncSession,
    org_id,
    days: int = 30,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    from zoneinfo import ZoneInfo

    days = _clamp_days(days)
    org_id = org_id
    start, end, _series_days, _meta = _range(days, False, from_date=from_date, to_date=to_date)
    is_custom = bool(_meta.get("custom"))
    tz_name = "UTC"
    local_end = (
        (end - timedelta(days=1)).astimezone(ZoneInfo(tz_name)).date()
        if is_custom
        else datetime.now(ZoneInfo(tz_name)).date()
    )
    local_day = func.date(func.timezone(tz_name, Booking.start_utc))

    def _bound(*conds):
        return [*conds, Booking.start_utc < end] if is_custom else list(conds)

    status_rows = (
        await db.execute(
            select(Booking.status, func.count().label("cnt"))
            .where(*_bound(Booking.org_id == org_id, Booking.start_utc >= start))
            .group_by(Booking.status)
        )
    ).all()
    bk_status = [(s, c) for s, c in status_rows]
    daily_rows = (
        await db.execute(
            select(local_day.label("day"), func.count().label("cnt"))
            .where(*_bound(Booking.org_id == org_id, Booking.start_utc >= start))
            .group_by(local_day)
        )
    ).all()
    daily = [(r.day, r.cnt) for r in daily_rows]
    _end_sql = " AND b.start_utc < :end" if is_custom else ""
    cal_rows = (
        await db.execute(
            text(
                f"\n                SELECT b.calendar_id AS ident, c.name AS name, COUNT(*) AS cnt\n                  FROM crm.bookings b\n                  LEFT JOIN crm.calendars c ON c.id = b.calendar_id\n                 WHERE b.org_id = :org_id AND b.start_utc >= :start{_end_sql}\n                 GROUP BY b.calendar_id, c.name\n                "
            ),
            {"org_id": str(org_id), "start": start, "end": end},
        )
    ).all()
    by_calendar = [(r.ident, r.name, r.cnt) for r in cal_rows]
    member_rows = (
        await db.execute(
            select(Booking.assigned_member_user_id, func.count().label("cnt"))
            .where(*_bound(Booking.org_id == org_id, Booking.start_utc >= start))
            .group_by(Booking.assigned_member_user_id)
        )
    ).all()
    by_member = [(r.assigned_member_user_id, None, r.cnt) for r in member_rows]
    _legacy_end_sql = " AND (meta->>'start')::timestamptz < :end" if is_custom else ""
    legacy_rows = (
        await db.execute(
            text(
                f"\n                SELECT date(timezone(:tz, (meta->>'start')::timestamptz)) AS day,\n                       COUNT(*) AS cnt\n                  FROM crm.activities\n                 WHERE org_id = :org AND kind = 'appointment'\n                   AND provider_message_id LIKE 'cal:%'\n                   AND (meta->>'start') IS NOT NULL\n                   AND (meta->>'start')::timestamptz >= :start{_legacy_end_sql}\n                 GROUP BY 1\n                "
            ),
            {"tz": tz_name, "org": str(org_id), "start": start, "end": end},
        )
    ).all()
    for r in legacy_rows:
        bk_status.append(("confirmed", int(r.cnt or 0)))
        daily.append((r.day, int(r.cnt or 0)))
    return reports.build_appointments(
        days=_series_days if is_custom else days,
        status_rows=bk_status,
        daily_rows=daily,
        by_calendar=by_calendar,
        by_member=by_member,
        end=local_end,
    )


async def calls_report(
    db: AsyncSession,
    org_id,
    days: int = 30,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    days = _clamp_days(days)
    org_id = str(org_id)
    start, end, series_days, _meta = _range(days, False, from_date=from_date, to_date=to_date)
    is_custom = bool(_meta.get("custom"))
    _end_sql = " AND created_at < :end" if is_custom else ""
    qp = {"org_id": org_id, "start": start, "end": end}
    status_rows = (
        await db.execute(
            text(
                f"\n                SELECT status, COUNT(*) AS cnt\n                  FROM crm.calls\n                 WHERE org_id = :org_id AND created_at >= :start{_end_sql}\n                 GROUP BY status\n                "
            ),
            qp,
        )
    ).all()
    statuses = [(r.status, r.cnt) for r in status_rows]
    daily_rows = (
        await db.execute(
            text(
                f"\n                SELECT DATE(created_at) AS day, COUNT(*) AS cnt\n                  FROM crm.calls\n                 WHERE org_id = :org_id AND created_at >= :start{_end_sql}\n                 GROUP BY DATE(created_at)\n                "
            ),
            qp,
        )
    ).all()
    daily = [(r.day, r.cnt) for r in daily_rows]
    direction_rows = (
        await db.execute(
            text(
                f"\n                SELECT direction, COUNT(*) AS cnt\n                  FROM crm.calls\n                 WHERE org_id = :org_id AND created_at >= :start{_end_sql}\n                 GROUP BY direction\n                "
            ),
            qp,
        )
    ).all()
    directions = [(r.direction, r.cnt) for r in direction_rows]
    disp_rows = (
        await db.execute(
            text(
                f"\n                SELECT disposition, COUNT(*) AS cnt\n                  FROM crm.calls\n                 WHERE org_id = :org_id AND created_at >= :start{_end_sql}\n                 GROUP BY disposition\n                "
            ),
            qp,
        )
    ).all()
    dispositions = [(r.disposition, r.cnt) for r in disp_rows]
    dur_row = (
        await db.execute(
            text(
                f"\n                SELECT COALESCE(SUM(duration_sec), 0) AS total_dur,\n                       COUNT(*) FILTER (WHERE status IN ('answered','completed')) AS answered\n                  FROM crm.calls\n                 WHERE org_id = :org_id AND created_at >= :start{_end_sql}\n                "
            ),
            qp,
        )
    ).one()
    return reports.build_calls(
        days=series_days if is_custom else days,
        status_rows=statuses,
        daily_rows=daily,
        direction_rows=directions,
        dispositions=dispositions,
        total_duration_sec=float(dur_row.total_dur or 0),
        answered_calls=int(dur_row.answered or 0),
        end=(end - timedelta(days=1)).date() if is_custom else None,
    )


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


async def funnel_ratios(db: AsyncSession, org_id, days: int = 90) -> dict:
    from src.connectors.models import ConnectorRevenue

    org_id = org_id
    since = _window(days)
    leads = await db.scalar(
        select(func.count(Contact.id)).where(Contact.org_id == org_id, Contact.created_at >= since)
    )
    appointments = await db.scalar(
        select(func.count(Activity.id)).where(
            Activity.org_id == org_id, Activity.kind == "appointment", Activity.created_at >= since
        )
    )
    occurred = func.coalesce(ConnectorRevenue.occurred_at, ConnectorRevenue.created_at)
    customers = await db.scalar(
        select(func.count(func.distinct(ConnectorRevenue.contact_id))).where(
            ConnectorRevenue.org_id == org_id,
            ConnectorRevenue.contact_id.isnot(None),
            occurred >= since,
        )
    )
    revenue_cents = await db.scalar(
        select(func.coalesce(func.sum(ConnectorRevenue.amount_cents), 0)).where(
            ConnectorRevenue.org_id == org_id, occurred >= since
        )
    )
    won_opps = await db.scalar(
        select(func.count(Opportunity.id)).where(
            Opportunity.org_id == org_id,
            Opportunity.status == "won",
            Opportunity.updated_at >= since,
        )
    )
    leads_i = int(leads or 0)
    appts_i = int(appointments or 0)
    cust_i = int(customers or 0)
    return {
        "window_days": days,
        "leads": leads_i,
        "appointments": appts_i,
        "customers": cust_i,
        "won_opportunities": int(won_opps or 0),
        "revenue": round(int(revenue_cents or 0) / 100.0, 2),
        "ratios": {
            "lead_to_appointment": _ratio(appts_i, leads_i),
            "appointment_to_customer": _ratio(cust_i, appts_i),
            "lead_to_customer": _ratio(cust_i, leads_i),
        },
        "source": "crm+connector_revenue",
    }


async def revenue_by_channel_report(db: AsyncSession, org_id, days: int = 365) -> dict:
    org_id = org_id
    since = _window(days)
    rows = (
        await db.execute(
            text(
                "\n                SELECT c.acquisition_channel AS channel,\n                       (c.id IS NOT NULL) AS matched,\n                       COALESCE(SUM(si.amount_paid_cents), 0) AS revenue_cents,\n                       COUNT(DISTINCT si.stripe_customer_id) AS customers\n                FROM crm.stripe_invoices si\n                LEFT JOIN crm.contacts c\n                  ON c.org_id = :org\n                 AND lower(c.email) = lower(si.customer_email)\n                WHERE si.org_id = :org\n                  AND si.amount_paid_cents > 0\n                  AND COALESCE(si.paid_at, si.created_at_stripe, si.created_at) >= :since\n                GROUP BY c.acquisition_channel, (c.id IS NOT NULL)\n                "
            ),
            {"org": org_id, "since": since},
        )
    ).all()
    matched_rows: list[tuple[str | None, int, int]] = []
    unmatched_cents = 0
    for r in rows:
        if not r.matched:
            unmatched_cents += int(r.revenue_cents or 0)
        else:
            matched_rows.append((r.channel, int(r.revenue_cents or 0), int(r.customers or 0)))
    result = reports.revenue_by_channel(matched_rows, unmatched_revenue_cents=unmatched_cents)
    result.update(
        {
            "available": True,
            "window_days": days,
            "source": "crm.stripe_invoices + crm.contacts.acquisition_channel",
        }
    )
    return result


async def attribution_report(
    db: AsyncSession,
    org_id,
    from_date: str | None = None,
    to_date: str | None = None,
    meta_spend: float | None = None,
    google_spend: float | None = None,
) -> dict:
    org_id = str(org_id)
    cf = _parse_date(from_date)
    ct = _parse_date(to_date)
    cohort_start = cf
    cohort_end = ct + timedelta(days=1) if ct is not None else None
    bound_sql = ""
    if cohort_start is not None:
        bound_sql += " AND c.created_at >= :start"
    if cohort_end is not None:
        bound_sql += " AND c.created_at < :end"
    qp: dict = {"org": org_id, "start": cohort_start, "end": cohort_end}
    channel_sql = text(
        f"\n        WITH base AS (\n          SELECT c.id, c.acquisition_channel AS channel\n            FROM crm.contacts c\n           WHERE c.org_id = :org{bound_sql}\n        ),\n        opp AS (\n          SELECT contact_id,\n                 bool_or(external_source = 'jobber') AS has_opp,\n                 bool_or(external_source = 'jobber' AND status = 'won') AS has_won\n            FROM crm.opportunities\n           WHERE org_id = :org AND contact_id IS NOT NULL\n           GROUP BY contact_id\n        ),\n        rev AS (\n          SELECT contact_id, SUM(amount_cents) AS cents\n            FROM crm.connector_revenue\n           WHERE org_id = :org AND contact_id IS NOT NULL\n           GROUP BY contact_id\n        )\n        SELECT b.channel AS channel,\n               COUNT(*) AS leads,\n               COUNT(*) FILTER (WHERE opp.has_opp) AS leads_with_opp,\n               COUNT(*) FILTER (WHERE opp.has_won) AS leads_won,\n               COUNT(*) FILTER (WHERE rev.cents > 0) AS leads_with_revenue,\n               COALESCE(SUM(rev.cents), 0) AS revenue_cents\n          FROM base b\n          LEFT JOIN opp ON opp.contact_id = b.id\n          LEFT JOIN rev ON rev.contact_id = b.id\n         GROUP BY b.channel\n        "
    )
    channel_rows = [
        {
            "channel": r.channel,
            "leads": int(r.leads or 0),
            "leads_with_opp": int(r.leads_with_opp or 0),
            "leads_won": int(r.leads_won or 0),
            "leads_with_revenue": int(r.leads_with_revenue or 0),
            "revenue_cents": int(r.revenue_cents or 0),
        }
        for r in (await db.execute(channel_sql, qp)).all()
    ]
    ad_sql = text(
        f"\n        WITH base AS (\n          SELECT c.id, c.acquisition_channel AS channel,\n                 c.attribution->>'ad_id' AS ad_id\n            FROM crm.contacts c\n           WHERE c.org_id = :org\n             AND c.acquisition_channel IN ('meta', 'google'){bound_sql}\n        ),\n        opp AS (\n          SELECT contact_id,\n                 bool_or(external_source = 'jobber' AND status = 'won') AS has_won\n            FROM crm.opportunities\n           WHERE org_id = :org AND contact_id IS NOT NULL\n           GROUP BY contact_id\n        ),\n        rev AS (\n          SELECT contact_id, SUM(amount_cents) AS cents\n            FROM crm.connector_revenue\n           WHERE org_id = :org AND contact_id IS NOT NULL\n           GROUP BY contact_id\n        )\n        SELECT b.channel AS channel, b.ad_id AS ad_id,\n               COUNT(*) AS leads,\n               COUNT(*) FILTER (WHERE opp.has_won) AS leads_won,\n               COALESCE(SUM(rev.cents), 0) AS revenue_cents\n          FROM base b\n          LEFT JOIN opp ON opp.contact_id = b.id\n          LEFT JOIN rev ON rev.contact_id = b.id\n         GROUP BY b.channel, b.ad_id\n        "
    )
    ad_rows: list[dict] = [
        {
            "channel": r.channel,
            "ad_id": r.ad_id,
            "leads": int(r.leads or 0),
            "leads_won": int(r.leads_won or 0),
            "revenue_cents": int(r.revenue_cents or 0),
        }
        for r in (await db.execute(ad_sql, qp)).all()
    ]
    spend_by_channel: dict[str, float] = {}
    if meta_spend:
        spend_by_channel["meta"] = float(meta_spend)
    if google_spend:
        spend_by_channel["google"] = float(google_spend)
    chain = reports.attribution_chain(
        channel_rows=channel_rows, ad_rows=ad_rows, spend_by_channel=spend_by_channel
    )
    chain.update(
        {
            "available": True,
            "channel_column": True,
            "cohort": {
                "from": cohort_start.date().isoformat() if cohort_start else None,
                "to": (cohort_end - timedelta(days=1)).date().isoformat() if cohort_end else None,
            },
            "source": "crm.contacts.acquisition_channel + crm.opportunities(external_source='jobber') + crm.connector_revenue",
            "roas_note": "ROAS uses INPUT ad spend (meta_spend/google_spend). apps/api does not read the ad-platform spend tables (DUPLICATE-IN); pass spend to compute ROAS.",
        }
    )
    return chain


def _parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        v = s.strip().replace("Z", "+00:00")
        dt = (
            datetime.fromisoformat(v)
            if "T" in v or " " in v
            else datetime.fromisoformat(v + "T00:00:00")
        )
    except (ValueError, TypeError):
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _range(
    days: int, today: bool, *, from_date: str | None = None, to_date: str | None = None
) -> tuple[datetime, datetime, int, dict]:
    now = datetime.now(UTC)
    cf, ct = (_parse_date(from_date), _parse_date(to_date))
    if cf is not None:
        start = cf
        end = min(now, ct + timedelta(days=1) if ct is not None else now)
        if end <= start:
            end = min(now, start + timedelta(days=1))
        last_day = (end - timedelta(days=1)).date()
        series_days = max(1, min(366, (last_day - start.date()).days + 1))
        meta = {
            "days": days,
            "today": False,
            "custom": True,
            "from_date": start.date().isoformat(),
            "to_date": (end - timedelta(days=1)).date().isoformat(),
            "start": start.isoformat(),
            "end": end.isoformat(),
        }
        return (start, end, series_days, meta)
    if today:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        series_days = 1
    else:
        start = now - timedelta(days=days)
        series_days = days
    meta = {
        "days": days,
        "today": today,
        "custom": False,
        "start": start.isoformat(),
        "end": now.isoformat(),
    }
    return (start, now, series_days, meta)


class ReportsWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def dashboard(self, days: int) -> dict:
        return await dashboard_report(self.db, self.scope.organization_id, days)

    async def appointments(self, days: int, from_date: str | None, to_date: str | None) -> dict:
        return await appointments_report(
            self.db, self.scope.organization_id, days, from_date, to_date
        )

    async def calls(self, days: int, from_date: str | None, to_date: str | None) -> dict:
        return await calls_report(self.db, self.scope.organization_id, days, from_date, to_date)

    async def funnel_ratios(self, days: int) -> dict:
        return await funnel_ratios(self.db, self.scope.organization_id, days)

    async def revenue(self, days: int) -> dict:
        invoices = StripeInvoice
        rows = (await self.db.execute(
            select(invoices.currency, func.sum(invoices.amount_paid_cents).label("amount"),
                   func.count(invoices.id).label("invoice_count"))
            .where(invoices.org_id == self.scope.organization_id, invoices.amount_paid_cents > 0,
                   func.coalesce(invoices.paid_at, invoices.created_at_stripe, invoices.created_at) >= _window(days))
            .group_by(invoices.currency).order_by(invoices.currency)
        )).all()
        return {"totals": [{"currency": row.currency, "amount_cents": int(row.amount),
                            "invoice_count": row.invoice_count} for row in rows]}

    async def revenue_by_channel(self, days: int) -> dict:
        return await revenue_by_channel_report(self.db, self.scope.organization_id, days)

    async def attribution(
        self,
        from_date: str | None,
        to_date: str | None,
        meta_spend: float | None,
        google_spend: float | None,
    ) -> dict:
        return await attribution_report(
            self.db, self.scope.organization_id, from_date, to_date, meta_spend, google_spend
        )
