from __future__ import annotations
import logging
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.agent_governance import AgentProposal
from src.services.agent_governance import create_proposal

log = logging.getLogger(__name__)
DEFAULT_DAILY_CAP = 15
AGENT_PREFIX = "agent:"
DEFAULT_LLM_DAILY_SPEND_USD = Decimal("25")
SETTING_LLM_DAILY_SPEND = "llm_daily_spend_usd"
SPEND_LIMIT_SETTINGS_KEY = "agent_proposal_spend_limit"
DEFAULT_SPEND_LIMIT: float | None = None


def proposal_spend(payload: dict | None, provenance: dict | None = None) -> float:
    for source in (payload or {}, provenance or {}):
        raw = source.get("spend_amount") if isinstance(source, dict) else None
        if raw is None:
            continue
        try:
            amount = float(raw)
        except (TypeError, ValueError):
            continue
        if amount > 0:
            return amount
    return 0.0


def spend_limit_from_settings(settings: dict | None) -> float | None:
    if not settings:
        return DEFAULT_SPEND_LIMIT
    raw = settings.get(SPEND_LIMIT_SETTINGS_KEY)
    if raw is None:
        return DEFAULT_SPEND_LIMIT
    try:
        limit = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_SPEND_LIMIT
    return limit if limit > 0 else DEFAULT_SPEND_LIMIT


def cap_from_settings(settings: dict | None) -> int:
    if not settings:
        return DEFAULT_DAILY_CAP
    raw = settings.get("agent_proposal_cap")
    if raw is None:
        return DEFAULT_DAILY_CAP
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_DAILY_CAP
    return max(1, min(200, n))


async def resolve_cap(db: AsyncSession, org_id: uuid.UUID) -> int:
    row = (
        await db.execute(
            text("SELECT settings FROM crm.organizations WHERE id=:o"), {"o": str(org_id)}
        )
    ).scalar()
    return cap_from_settings(row if isinstance(row, dict) else None)


async def llm_daily_spend_cap(session: AsyncSession, org_id: uuid.UUID) -> Decimal:
    row = (
        await session.execute(
            text("SELECT settings FROM crm.organizations WHERE id=:o"), {"o": str(org_id)}
        )
    ).scalar()
    settings_obj = row if isinstance(row, dict) else None
    if not settings_obj or SETTING_LLM_DAILY_SPEND not in settings_obj:
        log.warning("agent_budget.llm_daily_spend_cap default org=%s reason=missing", org_id)
        return DEFAULT_LLM_DAILY_SPEND_USD
    raw = settings_obj.get(SETTING_LLM_DAILY_SPEND)
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        log.warning(
            "agent_budget.llm_daily_spend_cap default org=%s reason=invalid raw=%r", org_id, raw
        )
        return DEFAULT_LLM_DAILY_SPEND_USD
    if value.is_nan() or value.is_infinite():
        log.warning(
            "agent_budget.llm_daily_spend_cap default org=%s reason=non_finite raw=%r", org_id, raw
        )
        return DEFAULT_LLM_DAILY_SPEND_USD
    if value < 0:
        log.warning(
            "agent_budget.llm_daily_spend_cap default org=%s reason=negative raw=%r", org_id, raw
        )
        return DEFAULT_LLM_DAILY_SPEND_USD
    return value


async def resolve_spend_limit(db: AsyncSession, org_id: uuid.UUID) -> float | None:
    row = (
        await db.execute(
            text("SELECT settings FROM crm.organizations WHERE id=:o"), {"o": str(org_id)}
        )
    ).scalar()
    return spend_limit_from_settings(row if isinstance(row, dict) else None)


async def todays_applied_spend(db: AsyncSession, org_id: uuid.UUID) -> float:
    rows = (
        await db.execute(
            text(
                "SELECT payload, provenance FROM crm.agent_proposals WHERE org_id=:o AND status='applied' AND decided_at >= date_trunc('day', now() AT TIME ZONE 'utc')"
            ),
            {"o": str(org_id)},
        )
    ).all()
    return sum((proposal_spend(payload, provenance) for payload, provenance in rows))


async def spend_decision(
    db: AsyncSession, org_id: uuid.UUID, *, requested: float
) -> dict[str, Any]:
    limit = await resolve_spend_limit(db, org_id)
    used = await todays_applied_spend(db, org_id)
    requested = max(0.0, float(requested))
    total = used + requested
    allowed = limit is None or total <= limit
    return {
        "allowed": allowed,
        "limit": limit,
        "used": used,
        "requested": requested,
        "total": total,
    }


async def todays_agent_proposal_count(db: AsyncSession, org_id: uuid.UUID) -> int:
    return int(
        (
            await db.execute(
                text(
                    "SELECT count(*) FROM crm.agent_proposals WHERE org_id=:o AND agent LIKE :pfx AND created_at >= date_trunc('day', now() AT TIME ZONE 'utc')"
                ),
                {"o": str(org_id), "pfx": AGENT_PREFIX + "%"},
            )
        ).scalar()
        or 0
    )


async def pending_duplicate_exists(
    db: AsyncSession, org_id: uuid.UUID, *, agent: str, kind: str, target_id: uuid.UUID | None
) -> bool:
    if target_id is None:
        return False
    return bool(
        (
            await db.execute(
                text(
                    "SELECT 1 FROM crm.agent_proposals WHERE org_id=:o AND agent=:a AND kind=:k AND target_id=:t AND status='pending' LIMIT 1"
                ),
                {"o": str(org_id), "a": agent, "k": kind, "t": str(target_id)},
            )
        ).scalar()
    )


async def gate_proposal(
    db: AsyncSession, org_id: uuid.UUID, *, agent: str, kind: str, target_id: uuid.UUID | None
) -> dict[str, Any]:
    if await pending_duplicate_exists(db, org_id, agent=agent, kind=kind, target_id=target_id):
        return {"allowed": False, "reason": "duplicate", "used": None, "cap": None, "remaining": 0}
    cap = await resolve_cap(db, org_id)
    used = await todays_agent_proposal_count(db, org_id)
    if used >= cap:
        return {"allowed": False, "reason": "cap_reached", "used": used, "cap": cap, "remaining": 0}
    return {"allowed": True, "reason": "ok", "used": used, "cap": cap, "remaining": cap - used}


async def create_capped_proposal(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    agent: str,
    kind: str,
    title: str,
    summary: str,
    payload: dict,
    provenance: dict | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    risk: str = "low",
    priority: int = 0,
    channel: str = "ai-proposals",
) -> tuple[AgentProposal | None, dict[str, Any]]:
    decision = await gate_proposal(db, org_id, agent=agent, kind=kind, target_id=target_id)
    if not decision["allowed"]:
        log.info(
            "agent_budget.deferred org=%s agent=%s kind=%s target=%s reason=%s",
            org_id,
            agent,
            kind,
            target_id,
            decision["reason"],
        )
        return (None, decision)
    prov = dict(provenance or {})
    prov.setdefault("priority", int(max(0, min(100, priority))))
    prop = await create_proposal(
        db,
        org_id=org_id,
        agent=agent,
        kind=kind,
        title=title,
        summary=summary,
        payload=payload,
        provenance=prov,
        target_type=target_type,
        target_id=target_id,
        risk=risk,
        channel=channel,
    )
    return (prop, decision)
