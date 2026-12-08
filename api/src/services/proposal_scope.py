from __future__ import annotations
from src.core.config import settings as product_settings
import logging
import re
import uuid
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from src.agents.llm import LlmError, chat_json
from src.services.agent_enrich import _recent_touchpoint_text

log = logging.getLogger(__name__)
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intro": {
            "type": "string",
            "description": "1-2 sentence opening that references the prospect's situation.",
        },
        "scope": {
            "type": "string",
            "description": "4-7 newline-separated bullet lines, each starting with '- '. Each bullet names ONE concrete deliverable taken from the provided package deliverable list (tightened wording is fine; new services are not). No prices, no outcome promises, no timelines.",
        },
        "personalization_notes": {
            "type": "string",
            "description": f"Short note on which {product_settings.app_name} facts were used (or 'no context - generic').",
        },
    },
    "required": ["intro", "scope", "personalization_notes"],
    "additionalProperties": False,
}
_SYSTEM = "Write a concise proposal introduction and scope using only the supplied deliverables. Leave pricing to the pricing section."


def _force_bullets(scope: str, *, max_lines: int = 7) -> str:
    lines = [ln.strip() for ln in (scope or "").splitlines() if ln.strip()]
    if lines and all((ln.startswith("- ") for ln in lines)):
        return "\n".join(lines[:max_lines])
    sentences = [s.strip() for s in re.split("(?<=[.!?])\\s+", " ".join(lines)) if s.strip()]
    bullets = [f"- {s.rstrip('.')}" for s in sentences[:max_lines]]
    return "\n".join(bullets) if bullets else scope


_MONEY_RE = re.compile(
    "(\\$\\s?\\d[\\d,]*(\\.\\d+)?)|(\\b\\d[\\d,]*(\\.\\d+)?\\s?(?:dollars?|usd|bucks)\\b)|(\\b\\d[\\d,]*(\\.\\d+)?\\s?(?:%|percent\\b))",
    re.IGNORECASE,
)


def contains_money(text: str) -> bool:
    return bool(_MONEY_RE.search(text or ""))


def scope_source_from_offer(offer_row: Any) -> str:
    parts: list[str] = [(getattr(offer_row, "summary", "") or "").strip()]
    for item in getattr(offer_row, "value_stack", None) or []:
        if not isinstance(item, dict):
            continue
        label = (item.get("label") or "").strip()
        detail = (item.get("detail") or "").strip()
        if label and detail:
            parts.append(f"- {label}: {detail}")
        elif label:
            parts.append(f"- {label}")
    text = "\n".join((p for p in parts if p)).strip()
    return text or (getattr(offer_row, "name", "") or "")


def _scrub_money(
    data: dict[str, Any], offer_name: str, scope_source_text: str
) -> tuple[dict[str, Any], bool]:
    fb = _fallback(offer_name, scope_source_text)
    clean = dict(data)
    scrubbed = False
    for field in ("intro", "scope"):
        if contains_money(str(clean.get(field) or "")):
            clean[field] = fb[field]
            scrubbed = True
    if scrubbed:
        clean["personalization_notes"] = (
            str(clean.get("personalization_notes") or "").strip()
            + " [price guardrail: model wording stated a price - replaced with the package scope]"
        ).strip()
    return (clean, scrubbed)


def _fallback(offer_name: str, scope_source_text: str) -> dict[str, Any]:
    return {
        "intro": f"Thank you for the opportunity to partner with you. Here is how {product_settings.app_name} will deliver the {offer_name}.",
        "scope": scope_source_text,
        "personalization_notes": f"no {product_settings.app_name} context available - generic package scope",
        "grounded": False,
        "context_chars": 0,
    }


async def generate_scope(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    contact_id: uuid.UUID,
    contact_name: str | None,
    company: str | None,
    offer_name: str,
    offer_key: str,
    scope_source_text: str,
) -> dict[str, Any]:
    try:
        blob = await _recent_touchpoint_text(db, org_id, contact_id)
    except Exception as exc:
        log.warning("proposal_scope.context_failed contact=%s %s", contact_id, str(exc)[:160])
        blob = ""
    if not blob or len(blob.strip()) < 40:
        return _fallback(offer_name, scope_source_text)
    user = (
        f"PROSPECT: {contact_name or 'the prospect'}"
        + (f" at {company}" if company else "")
        + f"\n\nPACKAGE THE REP IS PROPOSING (deliverables - personalize the wording, do not restate prices):\n{scope_source_text}\n\n{product_settings.app_name} CONTEXT (recent SMS/email/call touchpoints with this prospect - ground the scope + intro in what they actually said/need):\n{blob[:8000]}"
    )
    try:
        data, _usage = await chat_json(
            system=_SYSTEM,
            user=user,
            schema=_SCHEMA,
            schema_name="proposal_scope",
            temperature=0.4,
            max_tokens=700,
            org_id=org_id,
            purpose="proposal_scope",
        )
    except LlmError as exc:
        log.warning("proposal_scope.llm_failed contact=%s %s", contact_id, str(exc)[:160])
        return _fallback(offer_name, scope_source_text)
    data, scrubbed = _scrub_money(data, offer_name, scope_source_text)
    if scrubbed:
        log.warning("proposal_scope.price_scrubbed contact=%s offer=%s", contact_id, offer_key)
    return {
        "intro": data.get("intro") or _fallback(offer_name, scope_source_text)["intro"],
        "scope": _force_bullets(data.get("scope") or scope_source_text),
        "personalization_notes": data.get("personalization_notes") or "",
        "grounded": True,
        "money_scrubbed": scrubbed,
        "context_chars": len(blob),
    }
