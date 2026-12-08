from __future__ import annotations
from typing import Any

SETTINGS_KEY = "feature_flags"
FLAG_DEFAULTS: dict[str, bool] = {
    "workflows.branching": True,
    "objects.associations": False,
    "objects.record_search": False,
    "conversations.sla": True,
    "conversations.team_inbox": True,
    "contacts.server_filters": True,
    "contacts.saved_views_server": True,
    "opportunities.forecast": True,
    "opportunities.lost_reasons": True,
    "calendars.resources": True,
    "health_nudges": False,
    "funnels.mobile_builder": True,
    "forms.builder": True,
    "links.trigger_links": True,
    "inbox.manual_actions": False,
    "inbox.snippets": True,
    "surfaces.conversations": True,
    "surfaces.contacts": True,
    "surfaces.opportunities": True,
    "surfaces.calendars": True,
    "surfaces.tasks": True,
    "surfaces.sales": True,
    "surfaces.marketing": True,
    "surfaces.reports": True,
    "surfaces.team": True,
    "surfaces.automation": True,
}
SURFACE_FLAGS: frozenset[str] = frozenset((k for k in FLAG_DEFAULTS if k.startswith("surfaces.")))
TENANT_SELF_SERVE_SURFACES: frozenset[str] = frozenset(
    {
        "surfaces.conversations",
        "surfaces.contacts",
        "surfaces.opportunities",
        "surfaces.calendars",
        "surfaces.tasks",
        "surfaces.sales",
        "surfaces.marketing",
        "surfaces.reports",
        "surfaces.automation",
    }
)


def known_flags() -> tuple[str, ...]:
    return tuple(sorted(FLAG_DEFAULTS))


def _extract_overrides(settings: dict[str, Any] | None) -> dict[str, bool]:
    raw = (settings or {}).get(SETTINGS_KEY)
    if not isinstance(raw, dict):
        return {}
    return {k: bool(v) for k, v in raw.items() if k in FLAG_DEFAULTS and isinstance(v, bool)}


def resolve_flags(settings: dict[str, Any] | None) -> dict[str, bool]:
    resolved = dict(FLAG_DEFAULTS)
    resolved.update(_extract_overrides(settings))
    return resolved


def flag_enabled(settings: dict[str, Any] | None, key: str) -> bool:
    if key not in FLAG_DEFAULTS:
        return False
    return resolve_flags(settings)[key]


def validate_overrides(overrides: Any) -> dict[str, bool]:
    if not isinstance(overrides, dict):
        raise ValueError("overrides must be an object of {flag_key: boolean}")
    clean: dict[str, bool] = {}
    for k, v in overrides.items():
        if k not in FLAG_DEFAULTS:
            raise ValueError(f"unknown feature flag {k!r}; known flags: {', '.join(known_flags())}")
        if not isinstance(v, bool):
            raise ValueError(f"flag {k!r} must be a boolean, got {type(v).__name__}")
        clean[k] = v
    return clean
