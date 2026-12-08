from __future__ import annotations
import logging
from typing import Any

logger = logging.getLogger(__name__)
_DEFAULT_POLICY: dict[str, Any] = {
    "enabled": False,
    "mode": "percent",
    "percent_bps": 0,
    "flat_cents": 0,
    "min_cents": 0,
    "max_cents": None,
}
_VALID_MODES = ("percent", "flat")


def normalize_policy(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    mode = raw.get("mode")
    if mode not in _VALID_MODES:
        mode = _DEFAULT_POLICY["mode"]

    def _nonneg_int(val: Any, default: int) -> int:
        try:
            n = int(val)
        except (TypeError, ValueError):
            return default
        return max(0, n)

    percent_bps = _nonneg_int(raw.get("percent_bps"), 0)
    percent_bps = min(percent_bps, 10000)
    flat_cents = _nonneg_int(raw.get("flat_cents"), 0)
    min_cents = _nonneg_int(raw.get("min_cents"), 0)
    max_raw = raw.get("max_cents")
    max_cents: int | None
    if max_raw in (None, "", "null"):
        max_cents = None
    else:
        max_cents = _nonneg_int(max_raw, 0)
    return {
        "enabled": bool(raw.get("enabled", False)),
        "mode": mode,
        "percent_bps": percent_bps,
        "flat_cents": flat_cents,
        "min_cents": min_cents,
        "max_cents": max_cents,
    }


def policy_from_org_settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    stored = (settings or {}).get("rebilling")
    return normalize_policy(stored)


def compute_application_fee_cents(policy: dict[str, Any] | None, total_cents: int) -> int:
    p = normalize_policy(policy)
    if not p["enabled"] or total_cents <= 0:
        return 0
    if p["mode"] == "flat":
        fee = p["flat_cents"]
    else:
        fee = (total_cents * p["percent_bps"] + 5000) // 10000
    if p["min_cents"]:
        fee = max(fee, p["min_cents"])
    if p["max_cents"] is not None:
        fee = min(fee, p["max_cents"])
    fee = max(0, min(fee, total_cents))
    return int(fee)


def resolve_application_fee_cents(
    *, explicit_cents: int | None, org_settings: dict[str, Any] | None, total_cents: int
) -> int:
    if explicit_cents is not None:
        return max(0, min(int(explicit_cents), total_cents))
    policy = policy_from_org_settings(org_settings)
    return compute_application_fee_cents(policy, total_cents)
