from __future__ import annotations
from datetime import datetime, timezone
from typing import Any


def _days_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
    except Exception:
        return None


_WARM_SOURCES = {"funnel", "website", "inbound", "referral", "form", "landscapers-v3"}
RUBRIC_VERSION: str = "1"


def score_from_context(ctx: dict[str, Any]) -> dict[str, Any]:
    sig = ctx.get("signals", {}) or {}
    contact = ctx.get("contact", {}) or {}
    factors: list[dict[str, Any]] = []

    def add(factor: str, points: int, detail: str) -> None:
        if points:
            factors.append({"factor": factor, "points": points, "detail": detail})

    d = _days_since(sig.get("last_inbound_at"))
    if d is None:
        add("no_inbound", 0, "never replied inbound")
    elif d <= 7:
        add("recent_reply", 30, f"replied {d:.0f}d ago")
    elif d <= 30:
        add("reply_30d", 18, f"replied {d:.0f}d ago")
    else:
        add("old_reply", 6, f"last reply {d:.0f}d ago")
    inbound = int(sig.get("inbound", 0) or 0)
    if inbound >= 3:
        add("engaged_thread", 15, f"{inbound} inbound messages")
    elif inbound >= 1:
        add("some_inbound", 8, f"{inbound} inbound message(s)")
    open_opps = int(sig.get("open_opps", 0) or 0)
    if open_opps >= 1:
        add("in_pipeline", 15, f"{open_opps} open opportunity(ies)")
    advanced = any(
        (
            (o.get("stage") or "") in ("Booked", "Pending Close", "Quoted")
            for o in ctx.get("opportunities", [])
        )
    )
    if advanced:
        add("advanced_stage", 12, "in an advanced stage (Booked/Quoted/Pending)")
    if sig.get("has_booking"):
        add("has_booking", 15, "has a booking on the calendar")
    if sig.get("has_call"):
        add("had_call", 10, "has a call in the activity history")
    src = (contact.get("source") or "").lower()
    if any((w in src for w in _WARM_SOURCES)):
        add("warm_source", 10, f"warm source ({contact.get('source')})")
    if contact.get("dnc"):
        add("dnc", -40, "marked Do-Not-Contact")
    score = max(0, min(100, sum((f["points"] for f in factors))))
    if contact.get("dnc"):
        score = min(score, 5)
    band = "hot" if score >= 70 else "warm" if score >= 40 else "cold"
    return {
        "score": score,
        "band": band,
        "factors": sorted(factors, key=lambda f: -abs(f["points"])),
        "contact_id": contact.get("id"),
    }
