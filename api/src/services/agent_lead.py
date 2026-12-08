from __future__ import annotations
import json
import logging
import uuid
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from src.agents.llm import LlmError, chat_json
from src.core.models.agent_governance import AgentProposal
from src.services.agent_context import build_contact_context
from src.services.agent_governance import create_proposal
from src.services.agent_memory import retrieve_similar

log = logging.getLogger(__name__)
AGENT = "agent:lead"
NEXT_ACTIONS = ["send_sms", "send_email", "book_call", "wait", "escalate", "mark_not_interested"]
_PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "next_action": {"type": "string", "enum": NEXT_ACTIONS},
        "draft_message": {
            "type": "string",
            "description": "the message to send IF the action is a send; else empty",
        },
        "reason": {
            "type": "string",
            "description": "one or two sentences: why this is the best next move, citing the context",
        },
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["next_action", "draft_message", "reason", "confidence"],
}
_SYS = "Respond using the provided facts and requested format."


async def plan_next_action(
    db: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID, *, channel: str = "ai-proposals"
) -> AgentProposal | None:
    ctx = await build_contact_context(db, contact_id, allowed_org_ids={org_id})
    if ctx is None:
        return None
    query = (
        (ctx["contact"].get("custom") or {}).get("service_need")
        or ctx["contact"].get("company")
        or next(
            (t["body"] for t in ctx["timeline"] if t["direction"] == "inbound" and t["body"]), ""
        )
        or "contact inquiry"
    )
    episodes = await retrieve_similar(db, org_id, query, k=3)
    episodes_block = ""
    if episodes:
        episodes_block = "\n\nRelevant prior outcomes:\n" + "\n".join(
            (f"- [{e['outcome']}] {e['summary']}" for e in episodes)
        )
    try:
        plan, _usage = await chat_json(
            system=_SYS,
            user="CONTACT CONTEXT (JSON):\n"
            + json.dumps(ctx, default=str)[:10000]
            + episodes_block,
            schema=_PLAN_SCHEMA,
            schema_name="lead_next_action",
            temperature=0.2,
            max_tokens=500,
            org_id=org_id,
            purpose="lead_next_action",
        )
    except LlmError as exc:
        log.warning("lead_agent.plan_failed %s", str(exc)[:200])
        return None
    action = plan["next_action"]
    msg = (plan.get("draft_message") or "").strip()
    reason = plan.get("reason") or ""
    name = ctx["contact"].get("name") or "this lead"
    action_label = {
        "send_sms": "Draft an SMS",
        "send_email": "Draft an email",
        "book_call": "Book a call",
        "wait": "Wait (ball in their court)",
        "escalate": "Escalate to a human",
        "mark_not_interested": "Mark Not Interested",
    }.get(action, action)
    summary = f"**Next action: {action_label}** for {name}.\n{reason}"
    if msg:
        summary += f'\n\n_Draft:_ "{msg}"'
    prop = await create_proposal(
        db,
        org_id=org_id,
        agent=AGENT,
        kind="lead_action",
        title=f"Next move for {name}: {action_label}",
        summary=summary,
        payload={"action": action, "message": msg, "confidence": plan.get("confidence")},
        provenance={
            "source": "lead_agent_plan",
            "signals": ctx.get("signals", {}),
            "episodes_used": [
                {"id": str(e["id"]), "outcome": e["outcome"], "matched_by": e.get("matched_by")}
                for e in episodes
            ],
        },
        target_type="contact",
        target_id=contact_id,
        risk="external_send" if action in ("send_sms", "send_email") else "low",
        channel=channel,
    )
    return prop
