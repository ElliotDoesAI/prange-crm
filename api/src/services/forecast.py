from __future__ import annotations
import re
from typing import Any, Iterable

_WON_STAGE_RE = re.compile("\\bwon\\b", re.IGNORECASE)
_LOST_STAGE_RE = re.compile("\\blost\\b", re.IGNORECASE)


def terminal_status_for_stage(stage_name: str | None) -> str | None:
    name = (stage_name or "").strip()
    if not name:
        return None
    if _WON_STAGE_RE.search(name):
        return "won"
    if _LOST_STAGE_RE.search(name):
        return "lost"
    return None


def _as_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def effective_probability(opp: Any, stage: Any) -> float | None:
    override = _as_float(getattr(opp, "forecast_probability", None))
    if override is not None:
        return override
    if stage is None:
        return None
    return _as_float(getattr(stage, "win_probability", None))


def weighted_value(value: Any, probability: float | None) -> float:
    v = _as_float(value)
    if v is None or probability is None:
        return 0.0
    return v * (probability / 100.0)


def weighted_total(items: Iterable[tuple[Any, float | None]]) -> float:
    return sum((weighted_value(value, prob) for value, prob in items))
