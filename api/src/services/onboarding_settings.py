from __future__ import annotations
from typing import Any

REAL_STEP_KEYS: tuple[str, ...] = ("geo_config", "geo_run", "phone_did", "go_live_billing")
DEFAULT_WELCOME_SUBJECT = "Welcome to {{business_name}}!"
DEFAULT_WELCOME_BODY = "Your workspace is ready. Open the setup checklist at {{dashboard_url}}."
ONBOARDING_DEFAULTS: dict[str, Any] = {
    "welcome_email": {
        "enabled": False,
        "subject": DEFAULT_WELCOME_SUBJECT,
        "body": DEFAULT_WELCOME_BODY,
    },
    "nudges": {"enabled": True, "cadence_hours": 24},
    "steps": {key: True for key in REAL_STEP_KEYS},
}
_SECTION_KEYS = ("welcome_email", "nudges", "steps")
CADENCE_HOURS_RANGE = (1, 336)
SUBJECT_MAX = 200
BODY_MAX = 5000


def merged_onboarding_settings(org_settings: dict | None) -> dict[str, Any]:
    stored = (org_settings or {}).get("onboarding") or {}
    out: dict[str, Any] = {}
    for section in _SECTION_KEYS:
        base = dict(ONBOARDING_DEFAULTS[section])
        val = stored.get(section)
        if isinstance(val, dict):
            base.update(val)
        out[section] = base
    return out


def validate_onboarding_patch(updates: dict[str, Any]) -> str | None:
    we = updates.get("welcome_email")
    if we is not None:
        if not isinstance(we, dict):
            return "welcome_email must be an object"
        for k, v in we.items():
            if k == "enabled":
                if not isinstance(v, bool):
                    return "welcome_email.enabled must be true or false"
            elif k == "subject":
                if not isinstance(v, str) or not 0 < len(v) <= SUBJECT_MAX:
                    return f"welcome_email.subject must be 1-{SUBJECT_MAX} characters"
            elif k == "body":
                if not isinstance(v, str) or not 0 < len(v) <= BODY_MAX:
                    return f"welcome_email.body must be 1-{BODY_MAX} characters"
            else:
                return f"unknown welcome_email key: {k}"
    nudges = updates.get("nudges")
    if nudges is not None:
        if not isinstance(nudges, dict):
            return "nudges must be an object"
        for k, v in nudges.items():
            if k == "enabled":
                if not isinstance(v, bool):
                    return "nudges.enabled must be true or false"
            elif k == "cadence_hours":
                lo, hi = CADENCE_HOURS_RANGE
                if not isinstance(v, int) or isinstance(v, bool) or (not lo <= v <= hi):
                    return f"nudges.cadence_hours must be an integer between {lo} and {hi}"
            else:
                return f"unknown nudges key: {k}"
    steps = updates.get("steps")
    if steps is not None:
        if not isinstance(steps, dict):
            return "steps must be an object"
        for k, v in steps.items():
            if k not in REAL_STEP_KEYS:
                return f"unknown step key: {k}"
            if not isinstance(v, bool):
                return f"steps.{k} must be true or false"
    return None


def apply_onboarding_patch(org_settings: dict | None, updates: dict[str, Any]) -> dict:
    settings_obj = dict(org_settings or {})
    blob = dict(settings_obj.get("onboarding") or {})
    for section in _SECTION_KEYS:
        val = updates.get(section)
        if not isinstance(val, dict):
            continue
        stored_section = blob.get(section)
        merged = dict(stored_section) if isinstance(stored_section, dict) else {}
        merged.update(val)
        blob[section] = merged
    settings_obj["onboarding"] = blob
    return settings_obj
