from __future__ import annotations
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

UTC = timezone.utc
WON_STATUSES = ("won",)
LOST_STATUSES = ("lost", "abandoned")
APPOINTMENT_STATUSES = ("confirmed", "rescheduled", "cancelled", "no_show", "showed")
ANSWERED_CALL_STATUSES = ("answered", "completed")
MISSED_CALL_STATUSES = ("failed", "voicemail", "no_answer", "initiated")


def _dense_days(days: int, *, end: date | None = None) -> list[date]:
    end = end or datetime.now(UTC).date()
    return [end - timedelta(days=i) for i in range(days - 1, -1, -1)]


def _iso(d: date) -> str:
    return d.isoformat()


def stage_distribution(
    stages: list[dict[str, Any]], opp_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    agg = {r["stage_id"]: r for r in opp_rows}
    out: list[dict[str, Any]] = []
    for st in sorted(stages, key=lambda s: (s.get("position", 0), str(s["id"]))):
        row = agg.get(st["id"], {})
        out.append(
            {
                "stage_id": str(st["id"]),
                "stage": st["name"],
                "position": st.get("position", 0),
                "count": int(row.get("count", 0) or 0),
                "value": float(row.get("value", 0) or 0),
            }
        )
    return out


def conversion_rate(total: int, won: int, lost: int) -> dict[str, Any]:
    total = int(total or 0)
    won = int(won or 0)
    lost = int(lost or 0)
    rate = won / total if total > 0 else 0.0
    return {
        "total": total,
        "won": won,
        "lost": lost,
        "open": max(0, total - won - lost),
        "rate": round(rate, 4),
    }


def pipeline_funnel(distribution: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(distribution, key=lambda d: d.get("position", 0))
    out: list[dict[str, Any]] = []
    prev_reach: int | None = None
    n = len(ordered)
    for i, st in enumerate(ordered):
        reach = sum((int(s["count"]) for s in ordered[i:n]))
        drop = prev_reach - reach if prev_reach is not None else 0
        drop_pct = drop / prev_reach if prev_reach and prev_reach > 0 else 0.0
        out.append(
            {
                "stage_id": st["stage_id"],
                "stage": st["stage"],
                "reach": reach,
                "drop": max(0, drop),
                "drop_pct": round(max(0.0, drop_pct), 4),
            }
        )
        prev_reach = reach
    return out


def daily_series(
    rows: Sequence[tuple[date, int]], days: int, *, end: date | None = None
) -> list[dict[str, Any]]:
    counts: dict[date, int] = defaultdict(int)
    for d, c in rows:
        key = d.date() if isinstance(d, datetime) else d
        counts[key] += int(c or 0)
    return [{"day": _iso(d), "count": counts.get(d, 0)} for d in _dense_days(days, end=end)]


def volume_by_kind(rows: Sequence[tuple[str, int]]) -> list[dict[str, Any]]:
    agg: dict[str, int] = defaultdict(int)
    for kind, c in rows:
        agg[kind or "unknown"] += int(c or 0)
    return [{"kind": k, "count": v} for k, v in sorted(agg.items(), key=lambda kv: (-kv[1], kv[0]))]


def build_dashboard(
    *,
    days: int,
    stages: list[dict[str, Any]],
    opp_by_stage: list[dict[str, Any]],
    opp_totals: dict[str, int],
    new_contacts: Sequence[tuple[date, int]],
    new_leads: Sequence[tuple[date, int]],
    activity_kinds: Sequence[tuple[str, int]],
    open_value: float,
    end: date | None = None,
) -> dict[str, Any]:
    dist = stage_distribution(stages, opp_by_stage)
    return {
        "days": days,
        "stage_distribution": dist,
        "conversion": conversion_rate(
            opp_totals.get("total", 0), opp_totals.get("won", 0), opp_totals.get("lost", 0)
        ),
        "funnel": pipeline_funnel(dist),
        "new_contacts": daily_series(new_contacts, days, end=end),
        "new_leads": daily_series(new_leads, days, end=end),
        "activity_volume": volume_by_kind(activity_kinds),
        "totals": {
            "open_value": round(float(open_value or 0), 2),
            "opportunities": opp_totals.get("total", 0),
            "new_contacts": sum((c for _, c in new_contacts)),
        },
    }


def appointment_status_counts(rows: Sequence[tuple[str, int]]) -> dict[str, int]:
    """Normalize booking-status counts into the canonical bucket set."""
    out = {s: 0 for s in APPOINTMENT_STATUSES}
    for status, c in rows:
        key = (status or "confirmed").lower()
        if key in out:
            out[key] += int(c or 0)
        else:
            out["confirmed"] += int(c or 0)
    out["total"] = sum((out[s] for s in APPOINTMENT_STATUSES))
    return out


def _named_breakdown(rows: Sequence[tuple[Any, str | None, int]]) -> list[dict[str, Any]]:
    agg: dict[tuple[str, str], int] = defaultdict(int)
    for ident, name, c in rows:
        key = (str(ident) if ident is not None else "", name or "Unassigned")
        agg[key] += int(c or 0)
    return [
        {"id": k[0] or None, "name": k[1], "count": v}
        for k, v in sorted(agg.items(), key=lambda kv: (-kv[1], kv[0][1]))
    ]


def build_appointments(
    *,
    days: int,
    status_rows: Sequence[tuple[str, int]],
    daily_rows: Sequence[tuple[date, int]],
    by_calendar: Sequence[tuple[Any, str | None, int]],
    by_member: Sequence[tuple[Any, str | None, int]],
    end: date | None = None,
) -> dict[str, Any]:
    return {
        "days": days,
        "status_counts": appointment_status_counts(status_rows),
        "series": daily_series(daily_rows, days, end=end),
        "by_calendar": _named_breakdown(by_calendar),
        "by_member": _named_breakdown(by_member),
    }


def call_outcome_counts(status_rows: Sequence[tuple[str, int]]) -> dict[str, float]:
    answered = 0
    missed = 0
    total = 0
    for status, c in status_rows:
        n = int(c or 0)
        total += n
        s = (status or "").lower()
        if s in ANSWERED_CALL_STATUSES:
            answered += n
        else:
            missed += n
    return {
        "total": total,
        "answered": answered,
        "missed": missed,
        "answer_rate": round(answered / total, 4) if total > 0 else 0.0,
    }


def disposition_mix(rows: Sequence[tuple[str | None, int]]) -> list[dict[str, Any]]:
    agg: dict[str, int] = defaultdict(int)
    for disp, c in rows:
        agg[disp or "none"] += int(c or 0)
    return [
        {"disposition": k, "count": v}
        for k, v in sorted(agg.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def build_calls(
    *,
    days: int,
    status_rows: Sequence[tuple[str, int]],
    daily_rows: Sequence[tuple[date, int]],
    direction_rows: Sequence[tuple[str, int]],
    dispositions: Sequence[tuple[str | None, int]],
    total_duration_sec: float,
    answered_calls: int,
    end: date | None = None,
) -> dict[str, Any]:
    outcomes = call_outcome_counts(status_rows)
    avg = total_duration_sec / answered_calls if answered_calls > 0 else 0.0
    direction = {"inbound": 0, "outbound": 0}
    for d, c in direction_rows:
        key = (d or "outbound").lower()
        if key in direction:
            direction[key] += int(c or 0)
    return {
        "days": days,
        "outcomes": outcomes,
        "direction": direction,
        "avg_duration_sec": round(avg, 1),
        "series": daily_series(daily_rows, days, end=end),
        "dispositions": disposition_mix(dispositions),
    }


def _rate(num: float, den: float) -> float:
    return round((num or 0) / den, 4) if den else 0.0


def _per(num: float, den: float) -> float | None:
    return round((num or 0) / den, 2) if den else None


def _median(values: list[float]) -> float:
    vals = sorted((float(v) for v in values if v is not None))
    n = len(vals)
    if n == 0:
        return 0.0
    mid = n // 2
    return float(vals[mid]) if n % 2 else (vals[mid - 1] + vals[mid]) / 2.0


DIALER_CONNECTED_DISPOSITIONS = ("interested", "not_interested", "callback")
DIALER_CONVERSATION_SECS = 60
DIALER_SHORT_CALL_SECS = 6
ABANDON_CEILING = 0.03
ABANDON_TARGET = 0.02




def did_reputation(rows: Sequence[tuple[Any, int, int, int, int]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for did, dials, short, oc, nc in rows:
        d = int(dials or 0)
        out.append(
            {
                "did": did or "unknown",
                "dials": d,
                "short_calls": int(short or 0),
                "short_call_rate": _rate(int(short or 0), d),
                "originator_cancels": int(oc or 0),
                "pre_ring_cancel_rate": _rate(int(oc or 0) + int(nc or 0), d),
            }
        )
    return sorted(out, key=lambda r: -r["dials"])




RR_TARGET = 0.2
PRR_TARGET = 0.05
ABR_TARGET = 0.03
RR_TO_PRR_TARGET = 0.25
PRR_TO_ABR_TARGET = 0.6
COST_PER_SEGMENT_USD = 0.004
VARIANT_PRIMARY_KPIS = ("rr", "prr", "abr")
SHOW_RATE_TARGET = 0.4
CLOSE_RATE_DISQUALIFY = 0.1
CLOSE_RATE_PROVEN = 0.25
CLOSE_RATE_STRONG = 0.3
SPEED_TO_LEAD_TARGET_MIN = 10.0
COLD_CALL_FUNNEL_TARGETS = {
    "dials_to_pitch": 0.1,
    "pitch_to_resonation": 0.6,
    "resonation_to_booked": 0.833,
    "booked_to_show": 0.4,
    "show_to_sale": 0.5,
}


def _close_rate_status(rate: float | None) -> str:
    if rate is None:
        return "untracked"
    if rate < CLOSE_RATE_DISQUALIFY:
        return "disqualify"
    if rate >= CLOSE_RATE_STRONG:
        return "strong"
    if rate >= CLOSE_RATE_PROVEN:
        return "proven"
    return "borderline"


def sales_scorecard(
    *,
    positives: int,
    claimed: int,
    dials: int,
    connects: int,
    conversations: int,
    booked: int,
    showed: int,
    no_show: int,
    won: int,
    speed_to_lead_mins: list[float] | None = None,
    claim_sla_mins: list[float] | None = None,
    tracks: list[dict[str, Any]] | None = None,
    cols_041: bool = False,
) -> dict[str, Any]:
    speed_to_lead_mins = [m for m in speed_to_lead_mins or [] if m is not None and m >= 0]
    claim_sla_mins = [m for m in claim_sla_mins or [] if m is not None and m >= 0]
    show_denom = showed + no_show
    show_rate = _rate(showed, show_denom) if show_denom else None
    close_rate = _rate(won, showed) if showed else None
    speed_med = round(_median(speed_to_lead_mins), 1) if speed_to_lead_mins else None
    claim_med = round(_median(claim_sla_mins), 1) if claim_sla_mins else None

    def _stage(num: int, den: int, target_key: str) -> dict[str, Any]:
        rate = _rate(num, den)
        target = COLD_CALL_FUNNEL_TARGETS[target_key]
        return {"num": num, "den": den, "rate": rate, "target": target, "on_target": rate >= target}

    return {
        "speed_to_lead_min": speed_med,
        "speed_to_lead_target_min": SPEED_TO_LEAD_TARGET_MIN,
        "speed_to_lead_on_target": speed_med is not None and speed_med <= SPEED_TO_LEAD_TARGET_MIN,
        "claim_sla_min": claim_med,
        "claimed": int(claimed or 0),
        "positives": int(positives or 0),
        "claim_rate": _rate(claimed, positives),
        "dials": int(dials or 0),
        "connects": int(connects or 0),
        "conversations": int(conversations or 0),
        "sets": int(booked or 0),
        "shows": int(showed or 0),
        "no_shows": int(no_show or 0),
        "closes": int(won or 0),
        "dials_per_set": _per(dials, booked),
        "show_rate": show_rate,
        "show_rate_target": SHOW_RATE_TARGET,
        "show_rate_on_target": show_rate is not None and show_rate >= SHOW_RATE_TARGET,
        "show_tracked": show_denom > 0,
        "close_rate": close_rate,
        "close_rate_status": _close_rate_status(close_rate),
        "close_rate_proven": CLOSE_RATE_PROVEN,
        "close_rate_disqualify": CLOSE_RATE_DISQUALIFY,
        "cold_call_funnel": {
            "dials_to_pitch": _stage(connects, dials, "dials_to_pitch"),
            "pitch_to_resonation": _stage(conversations, connects, "pitch_to_resonation"),
            "resonation_to_booked": _stage(booked, conversations, "resonation_to_booked"),
            "booked_to_show": _stage(showed, booked, "booked_to_show"),
            "show_to_sale": _stage(won, showed, "show_to_sale"),
            "proxy_note": "pitch=connect, resonation=conversation(>60s) - CRM has no discrete pitch/resonation event; these two stages are measured proxies.",
        },
        "tracks": list(tracks or []),
        "mig_041_columns": bool(cols_041),
    }


CHANNEL_LABELS = {
    "sms": "SMS",
    "cold_email": "Cold Email",
    "ig_dm": "Instagram DM",
    "referral": "Referral",
    "meta": "Meta (paid)",
    "google": "Google (paid)",
    "direct": "Direct / Unknown",
}
_CHANNEL_ORDER = ["sms", "cold_email", "ig_dm", "referral", "meta", "google", "direct"]


def _conv(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _channel_chain_row(
    *,
    channel: str | None,
    leads: int,
    leads_with_opp: int,
    leads_won: int,
    leads_with_revenue: int,
    revenue_cents: int,
    spend_usd: float | None,
) -> dict[str, Any]:
    key = channel if isinstance(channel, str) and channel in CHANNEL_LABELS else "direct"
    leads = int(leads or 0)
    revenue = round(int(revenue_cents or 0) / 100.0, 2)
    spend_val = float(spend_usd) if spend_usd is not None and spend_usd > 0 else None
    return {
        "channel": key,
        "label": CHANNEL_LABELS[key],
        "leads": leads,
        "leads_with_opp": int(leads_with_opp or 0),
        "leads_won": int(leads_won or 0),
        "leads_with_revenue": int(leads_with_revenue or 0),
        "revenue_cents": int(revenue_cents or 0),
        "revenue": revenue,
        "lead_to_opp_rate": _conv(int(leads_with_opp or 0), leads),
        "lead_to_won_rate": _conv(int(leads_won or 0), leads),
        "opp_to_won_rate": _conv(int(leads_won or 0), int(leads_with_opp or 0)),
        "revenue_per_lead": round(revenue / leads, 2) if leads else None,
        "spend": round(spend_val, 2) if spend_val is not None else None,
        "roas": round(revenue / spend_val, 2) if spend_val is not None else None,
        "roas_basis": "input_spend" if spend_val is not None else "no_spend",
    }


def attribution_chain(
    *,
    channel_rows: Sequence[dict[str, Any]],
    ad_rows: Sequence[dict[str, Any]] | None = None,
    spend_by_channel: dict[str, float] | None = None,
) -> dict[str, Any]:
    spend_by_channel = {k: float(v) for k, v in (spend_by_channel or {}).items() if v}
    agg: dict[str, dict[str, int]] = {}
    for r in channel_rows:
        ch = r.get("channel")
        key = ch if isinstance(ch, str) and ch in CHANNEL_LABELS else "direct"
        b = agg.setdefault(
            key,
            {
                "leads": 0,
                "leads_with_opp": 0,
                "leads_won": 0,
                "leads_with_revenue": 0,
                "revenue_cents": 0,
            },
        )
        b["leads"] += int(r.get("leads", 0) or 0)
        b["leads_with_opp"] += int(r.get("leads_with_opp", 0) or 0)
        b["leads_won"] += int(r.get("leads_won", 0) or 0)
        b["leads_with_revenue"] += int(r.get("leads_with_revenue", 0) or 0)
        b["revenue_cents"] += int(r.get("revenue_cents", 0) or 0)
    out_rows: list[dict[str, Any]] = []
    for key in _CHANNEL_ORDER:
        if key not in agg:
            continue
        b = agg[key]
        out_rows.append(_channel_chain_row(channel=key, spend_usd=spend_by_channel.get(key), **b))
    ad_out: list[dict[str, Any]] = []
    for r in ad_rows or []:
        ch = r.get("channel")
        key = ch if isinstance(ch, str) and ch in CHANNEL_LABELS else "direct"
        leads = int(r.get("leads", 0) or 0)
        rev_cents = int(r.get("revenue_cents", 0) or 0)
        ad_out.append(
            {
                "channel": key,
                "label": CHANNEL_LABELS[key],
                "ad_id": r.get("ad_id") or None,
                "leads": leads,
                "leads_won": int(r.get("leads_won", 0) or 0),
                "revenue_cents": rev_cents,
                "revenue": round(rev_cents / 100.0, 2),
            }
        )
    ad_out.sort(key=lambda a: (-a["revenue_cents"], -a["leads"]))
    t_leads = sum((r["leads"] for r in out_rows))
    t_opp = sum((r["leads_with_opp"] for r in out_rows))
    t_won = sum((r["leads_won"] for r in out_rows))
    t_rev_cents = sum((r["revenue_cents"] for r in out_rows))
    t_spend = sum((spend_by_channel.get(r["channel"], 0.0) for r in out_rows))
    totals = {
        "leads": t_leads,
        "leads_with_opp": t_opp,
        "leads_won": t_won,
        "revenue_cents": t_rev_cents,
        "revenue": round(t_rev_cents / 100.0, 2),
        "lead_to_opp_rate": _conv(t_opp, t_leads),
        "lead_to_won_rate": _conv(t_won, t_leads),
        "spend": round(t_spend, 2) if t_spend else None,
        "roas": round(t_rev_cents / 100.0 / t_spend, 2) if t_spend else None,
        "roas_basis": "input_spend" if t_spend else "no_spend",
    }
    return {"channels": out_rows, "by_ad": ad_out, "totals": totals}


def revenue_by_channel(
    rows: Sequence[tuple[str | None, int, int]], *, unmatched_revenue_cents: int = 0
) -> dict[str, Any]:
    agg: dict[str, dict[str, int]] = {}
    for channel, rev, customers in rows:
        key = channel if channel in CHANNEL_LABELS else "direct"
        bucket = agg.setdefault(key, {"revenue_cents": 0, "customers": 0})
        bucket["revenue_cents"] += int(rev or 0)
        bucket["customers"] += int(customers or 0)
    matched_total = sum((b["revenue_cents"] for b in agg.values()))
    out_rows = []
    for key in _CHANNEL_ORDER:
        if key not in agg:
            continue
        b = agg[key]
        out_rows.append(
            {
                "channel": key,
                "label": CHANNEL_LABELS[key],
                "revenue_cents": b["revenue_cents"],
                "revenue": round(b["revenue_cents"] / 100, 2),
                "customers": b["customers"],
                "pct_of_matched": round(100 * b["revenue_cents"] / matched_total, 1)
                if matched_total
                else 0.0,
            }
        )
    return {
        "rows": out_rows,
        "matched_revenue_cents": matched_total,
        "matched_revenue": round(matched_total / 100, 2),
        "unmatched_revenue_cents": int(unmatched_revenue_cents or 0),
        "unmatched_revenue": round(int(unmatched_revenue_cents or 0) / 100, 2),
        "total_revenue_cents": matched_total + int(unmatched_revenue_cents or 0),
        "total_revenue": round((matched_total + int(unmatched_revenue_cents or 0)) / 100, 2),
    }
