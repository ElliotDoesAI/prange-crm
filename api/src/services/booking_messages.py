from __future__ import annotations
import copy
import re
from typing import Any

DEFAULT_CONFIRMATION_SMS = "Your booking is confirmed {{when}}."
DEFAULT_REMINDER_SMS = "Reminder: your appointment for {{title}} starts in 30 minutes ({{start}}). Join here: {{meet_link}}"
DEFAULT_NO_SHOW_SMS = "Sorry we missed you for {{title}}. Reply here and we'll get you rebooked."
_REMINDER_EMAIL_SUBJECT = "Reminder: {{title}}"
_NO_SHOW_EMAIL_SUBJECT = "We missed you - {{title}}"
_REMINDER_KEY_RE = re.compile("^appt-reminder-\\d+m(-reschedule)?$")
_NOSHOW_KEY_RE = re.compile("^appt-noshow-followup-\\d+m$")
_MAX_OFFSET_MINUTES = 28 * 24 * 60
_MAX_DELAY_MINUTES = 30 * 24 * 60


def _default_messages() -> dict[str, Any]:
    return {
        "confirmation": {"text": DEFAULT_CONFIRMATION_SMS, "sms": True, "email": True},
        "reminders": [
            {"offset_minutes": 30, "text": DEFAULT_REMINDER_SMS, "sms": True, "email": False}
        ],
        "no_show_followups": [],
    }


def _clean_text(value: Any, default: str) -> str:
    return value if isinstance(value, str) and value.strip() else default


def _clean_int(value: Any, default: int, *, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = default
    return max(lo, min(n, hi))


def _norm_channel(msg: dict, default_text: str, *, default_email: bool) -> dict[str, Any]:
    return {
        "text": _clean_text(msg.get("text"), default_text),
        "sms": bool(msg.get("sms", True)),
        "email": bool(msg.get("email", default_email)),
    }


def _norm_reminder(msg: dict) -> dict[str, Any]:
    out = _norm_channel(msg, DEFAULT_REMINDER_SMS, default_email=False)
    out["offset_minutes"] = _clean_int(msg.get("offset_minutes"), 30, lo=1, hi=_MAX_OFFSET_MINUTES)
    return out


def _norm_no_show(msg: dict) -> dict[str, Any]:
    out = _norm_channel(msg, DEFAULT_NO_SHOW_SMS, default_email=False)
    out["delay_minutes"] = _clean_int(msg.get("delay_minutes"), 60, lo=1, hi=_MAX_DELAY_MINUTES)
    return out


def normalize_messages(raw: dict | None) -> dict[str, Any]:
    raw = raw or {}
    out = _default_messages()
    conf = raw.get("confirmation")
    if isinstance(conf, dict):
        out["confirmation"] = _norm_channel(conf, DEFAULT_CONFIRMATION_SMS, default_email=True)
    reminders = raw.get("reminders")
    if isinstance(reminders, list):
        out["reminders"] = [_norm_reminder(r) for r in reminders if isinstance(r, dict)]
    no_show = raw.get("no_show_followups")
    if isinstance(no_show, list):
        out["no_show_followups"] = [_norm_no_show(n) for n in no_show if isinstance(n, dict)]
    return out


def _is_nested_shape(cfg: dict) -> bool:
    return (
        isinstance(cfg.get("confirmation"), dict)
        or "reminders" in cfg
        or "no_show_followups" in cfg
    )


def _migrate_flat(cfg: dict) -> dict[str, Any]:
    conf_text = _clean_text(cfg.get("confirmation_sms"), DEFAULT_CONFIRMATION_SMS)
    rem_text = _clean_text(cfg.get("reminder_sms"), DEFAULT_REMINDER_SMS)
    return {
        "confirmation": {"text": conf_text, "sms": True, "email": True},
        "reminders": [{"offset_minutes": 30, "text": rem_text, "sms": True, "email": False}],
        "no_show_followups": [],
    }


def get_booking_messages(tenant: Any | None) -> dict[str, Any]:
    cfg = (tenant.agent_config or {}).get("booking_messages") or {} if tenant else {}
    if _is_nested_shape(cfg):
        return normalize_messages(cfg)
    if "confirmation_sms" in cfg or "reminder_sms" in cfg:
        return _migrate_flat(cfg)
    return _default_messages()


def _is_managed_key(key: Any) -> bool:
    return isinstance(key, str) and bool(_REMINDER_KEY_RE.match(key) or _NOSHOW_KEY_RE.match(key))


def _schedule_actions(
    *, text: str, sms: bool, email: bool, dedupe_prefix: str, timing: dict, email_subject: str
) -> list[dict]:
    actions: list[dict] = []
    if sms:
        actions.append(
            {
                "type": "schedule",
                **timing,
                "dedupe_key": f"{dedupe_prefix}:sms",
                "action": {"type": "send_sms", "body": text},
            }
        )
    if email:
        actions.append(
            {
                "type": "schedule",
                **timing,
                "dedupe_key": f"{dedupe_prefix}:email",
                "action": {
                    "type": "send_email",
                    "subject_template": email_subject,
                    "body_template": text,
                },
            }
        )
    return actions


def _build_managed_rules(messages: dict) -> list[dict]:
    out: list[dict] = []
    for rem in messages.get("reminders") or []:
        off = int(rem["offset_minutes"])
        actions = _schedule_actions(
            text=rem["text"],
            sms=bool(rem["sms"]),
            email=bool(rem["email"]),
            dedupe_prefix=f"appt:{{{{uid}}}}:r{off}",
            timing={"before_start_minutes": off},
            email_subject=_REMINDER_EMAIL_SUBJECT,
        )
        if not actions:
            continue
        out.append(
            {
                "key": f"appt-reminder-{off}m",
                "name": f"Appointment booked -> {off}-min-before reminder",
                "trigger": "appointment_booked",
                "enabled": True,
                "actions": copy.deepcopy(actions),
            }
        )
        out.append(
            {
                "key": f"appt-reminder-{off}m-reschedule",
                "name": f"Appointment rescheduled -> fresh {off}-min-before reminder",
                "trigger": "appointment_rescheduled",
                "enabled": True,
                "actions": copy.deepcopy(actions),
            }
        )
    for nsf in messages.get("no_show_followups") or []:
        delay = int(nsf["delay_minutes"])
        actions = _schedule_actions(
            text=nsf["text"],
            sms=bool(nsf["sms"]),
            email=bool(nsf["email"]),
            dedupe_prefix=f"appt:{{{{uid}}}}:noshow{delay}",
            timing={"delay_minutes": delay},
            email_subject=_NO_SHOW_EMAIL_SUBJECT,
        )
        if not actions:
            continue
        out.append(
            {
                "key": f"appt-noshow-followup-{delay}m",
                "name": f"Appointment no-show -> {delay}-min follow-up",
                "trigger": "appointment_no_show",
                "enabled": True,
                "actions": copy.deepcopy(actions),
            }
        )
    return out


def regenerate_appointment_rules(agent_config: dict, messages: dict) -> int:
    automations = agent_config.get("automations")
    if not isinstance(automations, dict):
        automations = {}
        agent_config["automations"] = automations
    rules = automations.get("rules")
    if not isinstance(rules, list):
        rules = []
    kept = [r for r in rules if not (isinstance(r, dict) and _is_managed_key(r.get("key")))]
    generated = _build_managed_rules(messages)
    automations["rules"] = kept + generated
    return len(generated)
