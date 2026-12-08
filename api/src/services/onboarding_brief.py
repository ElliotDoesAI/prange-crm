from __future__ import annotations
import logging
import uuid
from typing import Any
from src.core.config import settings

logger = logging.getLogger(__name__)
_RAW_CARD_LIMIT = 3500
_REDACT_KEYS = frozenset(
    {
        "ein", "street", "address", "addressstreet", "addresscity", "addressstate",
        "addresszip", "businessemail", "businessphone", "streetaddress", "businessaddress",
        "domainpassword",
        "domainusername",
        "domaintwofactorenabled",
        "steps",
        "crmaccessgranted",
        "adaccountcardadded",
        "adaccountcardconfirmed",
    }
)
_FIELD_LABELS: list[tuple[str, str]] = [
    ("businessName", "Business name"),
    ("legalBusinessName", "Legal business name"),
    ("dba", "DBA"),
    ("isSoleProprietor", "Sole proprietor"),
    ("ein", "EIN"),
    ("services", "Services"),
    ("serviceAreaPlaces", "Service area"),
    ("serviceAreaNote", "Service area note"),
    ("addressStreet", "Street"),
    ("addressCity", "City"),
    ("addressState", "State"),
    ("addressZip", "Zip"),
    ("businessEmail", "Business email"),
    ("businessPhone", "Business phone"),
    ("domain", "Domain"),
    ("hasDomain", "Has domain"),
    ("domainRegistrar", "Domain registrar"),
    ("gbpLink", "Google Business Profile"),
    ("facebookPageUrl", "Facebook page"),
    ("facebookUrl", "Facebook URL"),
    ("instagramHandle", "Instagram"),
    ("brandColor", "Brand color"),
    ("accentColor", "Accent color"),
    ("secondaryColor", "Secondary color"),
    ("logoUrl", "Logo"),
    ("headshotUrl", "Headshot"),
    ("offer_key", "Offer"),
    ("funnel_key", "Funnel"),
    ("metaBusinessId", "Meta Business ID"),
    ("metaAdAccountId", "Meta Ad Account"),
    ("pixelId", "Meta Pixel"),
]
_ENVELOPE_KEYS = frozenset({"_meta", "answers", "steps", "kickoffbooked"})
_NO_ANSWERS = "_(no intake answers captured)_"


def normalize_intake_data(intake_data: dict | None) -> dict:
    data = intake_data if isinstance(intake_data, dict) else {}
    out: dict = {}
    for key, value in data.items():
        if key.lower() in _ENVELOPE_KEYS:
            continue
        out[key] = value
    answers = data.get("answers")
    if isinstance(answers, dict):
        for key, value in answers.items():
            if key.lower() in _ENVELOPE_KEYS:
                continue
            out.setdefault(key, value)
    return out


def _fmt_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value if str(v).strip()]
        return ", ".join(items) if items else None
    if isinstance(value, dict):
        parts = [f"{k}: {v}" for k, v in value.items() if str(v).strip()]
        return "; ".join(parts) if parts else None
    s = str(value).strip()
    return s or None


def _clean_company(data: dict) -> str:
    for key in ("businessName", "legalBusinessName", "dba"):
        v = (data.get(key) or "").strip() if isinstance(data.get(key), str) else None
        if v:
            return v
    return "New client"


def format_raw_answers(data: dict) -> str:
    if not data:
        return _NO_ANSWERS
    lines: list[str] = []
    shown: set[str] = set()
    for key, label in _FIELD_LABELS:
        if key.lower() in _REDACT_KEYS:
            continue
        if key in data:
            rendered = _fmt_value(data.get(key))
            shown.add(key)
            if rendered is not None:
                lines.append(f"- **{label}:** {rendered}")
    for key in sorted(data.keys()):
        if key in shown or key.lower() in _REDACT_KEYS:
            continue
        rendered = _fmt_value(data.get(key))
        if rendered is not None:
            label = key.replace("_", " ").replace("-", " ").strip().capitalize()
            lines.append(f"- **{label}:** {rendered}")
    return "\n".join(lines) if lines else _NO_ANSWERS


def intake_has_answers(intake_data: dict | None) -> bool:
    return format_raw_answers(normalize_intake_data(intake_data)) != _NO_ANSWERS


def company_name(intake_data: dict | None) -> str | None:
    name = _clean_company(normalize_intake_data(intake_data))
    return name if name and name != "New client" else None


def _safe_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _safe_fields(item) for key, item in value.items()
            if key.lower().replace("_", "").replace("-", "") not in _REDACT_KEYS
        }
    if isinstance(value, list):
        return [_safe_fields(item) for item in value]
    return value


def _grounding_facts(data: dict) -> str:
    data = _safe_fields(data)
    parts: list[str] = []
    for key in sorted(data.keys()):
        if key.lower() in _REDACT_KEYS:
            continue
        rendered = _fmt_value(data.get(key))
        if rendered is not None:
            parts.append(f"{key} = {rendered}")
    return "\n".join(parts) if parts else "(no answers captured)"


def _fallback_summary(data: dict) -> str:
    company = _clean_company(data)
    services = _fmt_value(data.get("services"))
    area = _fmt_value(data.get("serviceAreaPlaces")) or _fmt_value(data.get("serviceAreaNote"))
    city_state = ", ".join([v for v in (data.get("addressCity"), data.get("addressState")) if v])
    offer = _fmt_value(data.get("offer_key"))
    funnel = _fmt_value(data.get("funnel_key"))
    bits: list[str] = [f"{company} just completed onboarding."]
    if services:
        bits.append(f"They provide: {services}.")
    if area:
        bits.append(f"Service area: {area}.")
    elif city_state:
        bits.append(f"Based in {city_state}.")
    if offer:
        bits.append(f"Offer: {offer}.")
    if funnel:
        bits.append(f"We're building their {funnel} funnel.")
    bits.append("Confirm the details below on the kickoff call.")
    return " ".join(bits)


_BRIEF_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {
            "type": "string",
            "description": "A tight kickoff-prep brief (4-8 sentences) covering who they are, what they sell, their service area, their brand, what we're building for them, and what to confirm on the call. STRICTLY grounded in the provided answers - never invent a fact that isn't in them.",
        }
    },
    "required": ["summary"],
}
_SYSTEM_PROMPT = "Respond using the provided facts and requested format."


async def build_brief(intake_data: dict | None, org_id: uuid.UUID | None = None) -> dict[str, str]:
    """Build the onboarding prep brief from the intake answers."""
    data = normalize_intake_data(intake_data)
    raw = format_raw_answers(data)
    summary: str
    if org_id is None:
        logger.warning("onboarding_brief.no_org fail_closed")
        summary = _fallback_summary(data)
        return {"summary": summary, "raw": raw}
    try:
        from src.agents.llm import LlmError, chat_json

        facts = _grounding_facts(data)
        user = f"Here are the client's onboarding answers (the ONLY source you may use):\n\n{facts}\n\nWrite the kickoff prep brief."
        result, _usage = await chat_json(
            system=_SYSTEM_PROMPT,
            user=user,
            schema=_BRIEF_SCHEMA,
            schema_name="onboarding_brief",
            temperature=0.2,
            max_tokens=500,
            org_id=org_id,
            purpose="onboarding_brief",
        )
        summary = (result.get("summary") or "").strip() or _fallback_summary(data)
    except Exception as exc:
        logger.warning("onboarding_brief.llm_failed %s", str(exc)[:200])
        summary = _fallback_summary(data)
    return {"summary": summary, "raw": raw}


def _deep_link(path: str) -> str:
    base = (settings.app_base_url or "").strip().rstrip("/")
    return f"{base}{path}" if base else path
