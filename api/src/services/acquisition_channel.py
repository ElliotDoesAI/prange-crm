from __future__ import annotations
from typing import Any

CHANNELS = ("sms", "cold_email", "ig_dm", "referral", "meta", "google", "direct")
DEFAULT_CHANNEL = "direct"
_SOURCE_CHANNEL = {"inbound-sms": "sms", "jobber": "referral"}


def _has(d: Any, key: str) -> bool:
    if not isinstance(d, dict):
        return False
    v = d.get(key)
    return v is not None and v != ""


def _utm_source(attribution: dict | None) -> str:
    if not isinstance(attribution, dict):
        return ""
    v = attribution.get("utm_source")
    return str(v).lower() if v else ""


def derive_channel(
    *, source: str | None = None, attribution: dict | None = None, custom: dict | None = None
) -> str:
    attribution = attribution if isinstance(attribution, dict) else None
    custom = custom if isinstance(custom, dict) else None
    if _has(attribution, "fbclid") or _has(attribution, "fbc") or _has(custom, "fbclid"):
        return "meta"
    if _has(attribution, "gclid") or _has(custom, "gclid"):
        return "google"
    utm = _utm_source(attribution)
    if utm in {"facebook", "fb", "instagram", "ig", "meta"}:
        return "meta"
    if utm in {"google", "adwords", "google-ads", "googleads"}:
        return "google"
    if source:
        mapped = _SOURCE_CHANNEL.get(source.strip().lower())
        if mapped:
            return mapped
    return DEFAULT_CHANNEL


def normalize_channel(value: str | None) -> str:
    if value and value.strip().lower() in CHANNELS:
        return value.strip().lower()
    return DEFAULT_CHANNEL
