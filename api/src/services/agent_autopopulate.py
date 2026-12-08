from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.agents.llm import LlmError, chat_json
from src.core.models.agent_governance import AgentProposal
from src.core.models.crm import Contact
from src.services.agent_governance import ALLOWED_CONTACT_FIELDS, create_proposal

log = logging.getLogger(__name__)
AGENT = "agent:autopopulate"
_CORE = ["first_name", "last_name", "company", "email"]
_CUSTOM = ["service_need", "address", "city", "state", "budget", "timeline"]
_EXTRACT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "field": {"type": "string", "enum": _CORE + _CUSTOM},
                    "value": {"type": "string"},
                    "quote": {
                        "type": "string",
                        "description": "verbatim transcript snippet the value came from",
                    },
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["field", "value", "quote", "confidence"],
            },
        }
    },
    "required": ["facts"],
}
_SYS = "Respond using the provided facts and requested format."


async def extract_contact_fields(
    transcript: str, summary: str | None = None, *, org_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    body = transcript[:12000]
    if summary:
        body = f"SUMMARY:\n{summary[:1500]}\n\nTRANSCRIPT:\n{body}"
    try:
        data, _usage = await chat_json(
            system=_SYS,
            user=body,
            schema=_EXTRACT_SCHEMA,
            schema_name="contact_facts",
            temperature=0.1,
            max_tokens=700,
            org_id=org_id,
            purpose="contact_facts",
        )
    except LlmError as exc:
        log.warning("autopopulate.extract_failed %s", str(exc)[:200])
        return []
    facts = data.get("facts") or []
    return [f for f in facts if f.get("confidence") in ("high", "medium") and f.get("value")]


def _missing_fields(contact: Contact, facts: list[dict]) -> tuple[dict, dict, dict]:
    custom = contact.custom or {}
    core_writes: dict[str, Any] = {}
    custom_writes: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    for f in facts:
        field, value, quote = (f["field"], f["value"].strip(), f.get("quote", ""))
        if not value:
            continue
        if field in _CORE and field in ALLOWED_CONTACT_FIELDS:
            if not getattr(contact, field, None):
                core_writes[field] = value
                provenance[field] = quote
        elif field in _CUSTOM:
            if not custom.get(field):
                custom_writes[field] = value
                provenance[field] = quote
    return (core_writes, custom_writes, provenance)


async def propose_autopopulate(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    contact_id: uuid.UUID,
    transcript: str,
    summary: str | None = None,
    source: str = "call",
    source_id: str | None = None,
    channel: str = "ai-proposals",
) -> AgentProposal | None:
    contact = (
        await db.execute(select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id))
    ).scalar_one_or_none()
    if contact is None:
        return None
    facts = await extract_contact_fields(transcript, summary, org_id=org_id)
    if not facts:
        return None
    core_writes, custom_writes, provenance = _missing_fields(contact, facts)
    if not core_writes and (not custom_writes):
        return None
    name = f"{contact.first_name or ''} {contact.last_name or ''}".strip() or "this contact"
    filled = ", ".join(list(core_writes) + list(custom_writes))
    prop = await create_proposal(
        db,
        org_id=org_id,
        agent=AGENT,
        kind="field_write",
        title=f"Auto-fill {filled} for {name}",
        summary=f"Heard on the {source} call - propose filling: "
        + "; ".join((f"**{k}** = {v}" for k, v in {**core_writes, **custom_writes}.items())),
        payload={"fields": core_writes, "custom": custom_writes},
        provenance={"source": source, "source_id": source_id, "facts": provenance},
        target_type="contact",
        target_id=contact_id,
        channel=channel,
    )
    return prop
