from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.agent_budget import create_capped_proposal, gate_proposal
from src.services.agent_chat_notifier import post_agent_notice
from src.services.agent_context import build_contact_context
from src.services.agent_lead import plan_next_action
from src.services.agent_runtime import MAX_STEPS, _decide_next, create_goal, emit_event
from src.services.lead_scoring import score_from_context

log = logging.getLogger(__name__)
AGENT_GOAL = "agent:goal"
GOAL_TEXT = "Review the booking inquiry."
_ACTION_LABEL = {
    "review_inquiry": "Review the inbound message",
    "book_call": "Book the call",
}


async def open_goals_for_cohort(
    db: AsyncSession, org_id: uuid.UUID, *, days: int = 21, limit: int = 10
) -> dict[str, Any]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT c.id\n                FROM crm.contacts c\n                JOIN crm.opportunities o ON o.contact_id=c.id AND o.org_id=c.org_id AND o.status='open'\n                WHERE c.org_id=:o\n                  AND EXISTS (\n                      SELECT 1 FROM crm.activities a\n                      WHERE a.org_id=:o AND a.contact_id=c.id AND a.direction='inbound'\n                        AND a.created_at > now() - make_interval(days => :days)\n                  )\n                  AND NOT EXISTS (\n                      SELECT 1 FROM crm.agent_goals g\n                      WHERE g.org_id=:o AND g.contact_id=c.id AND g.status='active'\n                  )\n                ORDER BY c.id\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "days": days, "lim": limit},
            )
        )
        .scalars()
        .all()
    )
    opened = 0
    for cid in rows:
        await create_goal(db, org_id, contact_id=cid, goal=GOAL_TEXT)
        opened += 1
    return {"org_id": str(org_id), "candidates": len(rows), "goals_opened": opened}


async def _terminal_goal(db: AsyncSession, g: Any, *, status: str, reason: str) -> None:
    await db.execute(
        text(
            "UPDATE crm.agent_goals SET status=:s, next_run_at=NULL, updated_at=now() WHERE id=:i"
        ),
        {"s": status, "i": str(g["id"])},
    )
    if status == "escalated":
        await emit_event(
            db,
            g["org_id"],
            "goal_escalated",
            {
                "goal_id": str(g["id"]),
                "contact_id": str(g["contact_id"]) if g["contact_id"] else None,
            },
            dedup_key=f"goal_escalated:{g['id']}",
        )
        await post_agent_notice(
            db,
            org_id=g["org_id"],
            channel="ai-proposals",
            author=AGENT_GOAL,
            author_name="Goal Agent",
            body=f"⚠️ Goal stuck after {g['step']} steps - your call. Goal: {g['goal']}\n_{reason}_",
            meta={"goal_id": str(g["id"]), "escalation": True},
        )
    await db.flush()


async def advance_due_goals(
    db: AsyncSession, org_id: uuid.UUID, *, limit: int = 15
) -> dict[str, Any]:
    goals = (
        (
            await db.execute(
                text(
                    "SELECT id, org_id, contact_id, goal, status, step, deadline FROM crm.agent_goals WHERE org_id=:o AND status='active' AND (next_run_at IS NULL OR next_run_at <= now()) ORDER BY next_run_at NULLS FIRST LIMIT :lim"
                ),
                {"o": str(org_id), "lim": limit},
            )
        )
        .mappings()
        .all()
    )
    proposed = deferred = terminal = 0
    for g in goals:
        if not g["contact_id"]:
            await _terminal_goal(db, g, status="escalated", reason="no contact")
            terminal += 1
            continue
        ctx = await build_contact_context(db, g["contact_id"], allowed_org_ids={org_id})
        if ctx is None:
            await _terminal_goal(db, g, status="escalated", reason="no context")
            terminal += 1
            continue
        deadline_passed = bool(g["deadline"] and g["deadline"] <= _now())
        decision = _decide_next(ctx, deadline_passed)
        action = decision["action"]
        if action == "done":
            await _terminal_goal(db, g, status="done", reason=decision["reason"])
            terminal += 1
            continue
        if action == "escalate" or int(g["step"]) >= MAX_STEPS:
            await _terminal_goal(db, g, status="escalated", reason=decision["reason"])
            terminal += 1
            continue
        if action == "wait":
            await db.execute(
                text(
                    "UPDATE crm.agent_goals SET next_run_at=now() + interval '1 day', updated_at=now() WHERE id=:i"
                ),
                {"i": str(g["id"])},
            )
            await db.flush()
            continue
        score = score_from_context(ctx).get("score", 0)
        name = ctx["contact"].get("name") or "this lead"
        label = _ACTION_LABEL.get(action, action)
        prop, decision_b = await create_capped_proposal(
            db,
            org_id,
            agent=AGENT_GOAL,
            kind="goal_step",
            title=f"Goal step for {name}: {label}",
            summary=f"**{label}** - {decision['reason']}",
            payload={"action": action, "message": "", "goal": g["goal"]},
            provenance={
                "source": "goal_loop",
                "goal_id": str(g["id"]),
                "step": int(g["step"]) + 1,
                "reason": decision["reason"],
            },
            target_type="contact",
            target_id=g["contact_id"],
            priority=int(score),
            risk="external_send" if action.startswith("send") else "low",
        )
        if prop is None:
            deferred += 1
            log.info("advance_due_goals deferred goal=%s reason=%s", g["id"], decision_b["reason"])
            continue
        await db.execute(
            text("UPDATE crm.agent_goals SET next_run_at=NULL, updated_at=now() WHERE id=:i"),
            {"i": str(g["id"])},
        )
        await db.flush()
        proposed += 1
    return {
        "org_id": str(org_id),
        "due": len(goals),
        "proposed": proposed,
        "deferred": deferred,
        "terminal": terminal,
    }


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


async def propose_next_best_actions(
    db: AsyncSession, org_id: uuid.UUID, *, days: int = 30, limit: int = 10
) -> dict[str, Any]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT DISTINCT c.id\n                FROM crm.contacts c\n                WHERE c.org_id=:o\n                  AND EXISTS (\n                      SELECT 1 FROM crm.activities a\n                      WHERE a.org_id=:o AND a.contact_id=c.id AND a.direction='inbound'\n                        AND a.created_at > now() - make_interval(days => :days)\n                  )\n                  AND NOT EXISTS (\n                      SELECT 1 FROM crm.agent_goals g\n                      WHERE g.org_id=:o AND g.contact_id=c.id AND g.status='active'\n                  )\n                ORDER BY c.id\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "days": days, "lim": limit},
            )
        )
        .scalars()
        .all()
    )
    proposed = deferred = skipped = 0
    for cid in rows:
        decision = await gate_proposal(
            db, org_id, agent="agent:lead", kind="lead_action", target_id=cid
        )
        if not decision["allowed"]:
            deferred += 1
            if decision["reason"] == "cap_reached":
                break
            continue
        prop = await plan_next_action(db, org_id, cid)
        if prop is None:
            skipped += 1
            continue
        proposed += 1
    return {
        "org_id": str(org_id),
        "candidates": len(rows),
        "proposed": proposed,
        "deferred": deferred,
        "skipped": skipped,
    }
