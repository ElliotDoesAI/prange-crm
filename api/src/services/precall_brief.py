from __future__ import annotations
import logging
from typing import Any

log = logging.getLogger(__name__)
_SOURCE_LABELS = {
    "funnel": "Funnel / quiz",
    "inbound-sms": "Inbound SMS",
    "jobber": "Jobber",
    "calcom-booking": "Calendar booking",
    "manual": "Manual entry",
}
_QUIZ_FIELDS: list[tuple[str, str]] = [
    ("main_thing_you_want_help_with_on_this_call", "Wants help with"),
    ("quiz_service_type", "Service needed"),
    ("form_service_interest", "Service interest"),
    ("quiz_service_frequency", "Frequency"),
    ("quiz_avg_ticket", "Avg ticket"),
    ("budget", "Budget"),
    ("quiz_decision_maker", "Decision maker"),
    ("quiz_start_timeline", "Timeline to start"),
    ("quiz_lead_source_funnel", "Lead-source funnel"),
]
_ATTRIB_FIELDS: list[tuple[str, str]] = [
    ("utm_source", "UTM source"),
    ("utm_medium", "UTM medium"),
    ("utm_campaign", "UTM campaign"),
    ("site_source_name", "Site / placement"),
    ("lead_segment", "Lead segment"),
]
_QUAL_FIELDS: list[tuple[str, str]] = [("qualification", "Qualification")]


def _fmt(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value if str(v).strip()]
        return ", ".join(items) if items else None
    s = str(value).strip()
    return s or None


def _section(custom: dict, fields: list[tuple[str, str]]) -> list[str]:
    out: list[str] = []
    for key, label in fields:
        rendered = _fmt(custom.get(key))
        if rendered is not None:
            out.append(f"- **{label}:** {rendered}")
    return out


def build_precall_brief(contact: Any | None) -> dict[str, Any]:
    if contact is None:
        return {"text": "_No contact on this booking._", "has_data": False}
    custom = getattr(contact, "custom", None)
    custom = custom if isinstance(custom, dict) else {}
    tags = getattr(contact, "tags", None)
    tags = [str(t) for t in tags] if isinstance(tags, (list, tuple)) else []
    source = (getattr(contact, "source", None) or "").strip()
    name = (getattr(contact, "full_name", None) or "").strip() or "this lead"
    company = (getattr(contact, "company", None) or "").strip()
    header = f"**Pre-call brief - {name}**"
    if company:
        header += f" · {company}"
    lines: list[str] = [header, ""]
    src_label = _SOURCE_LABELS.get(source, source or "Unknown")
    lines.append(f"- **Lead source:** {src_label}")
    attrib = _section(custom, _ATTRIB_FIELDS)
    lines.extend(attrib)
    quiz = _section(custom, _QUIZ_FIELDS)
    if quiz:
        lines.append("")
        lines.append("**Their answers**")
        lines.extend(quiz)
    qual = _section(custom, _QUAL_FIELDS)
    if qual:
        lines.append("")
        lines.append("**Qualification**")
        lines.extend(qual)
    if tags:
        lines.append("")
        lines.append(f"- **Tags:** {', '.join(tags)}")
    has_data = bool(attrib or quiz or qual or source)
    return {"text": "\n".join(lines), "has_data": has_data}
