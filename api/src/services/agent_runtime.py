from __future__ import annotations
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.agent_chat_notifier import post_agent_notice
from src.services.agent_context import build_contact_context

log = logging.getLogger(__name__)
MAX_STEPS = 6
OUTBOX_MAX_ATTEMPTS = 5
OUTBOX_LEASE_SECONDS = 30


async def emit_event(
    db: AsyncSession,
    org_id: uuid.UUID,
    event_type: str,
    payload: dict | None = None,
    *,
    dedup_key: str | None = None,
) -> uuid.UUID | None:
    row = (
        await db.execute(
            text(
                "\n                INSERT INTO crm.agent_events (org_id, event_type, payload, dedup_key)\n                VALUES (:o, :t, CAST(:p AS jsonb), :d)\n                ON CONFLICT (dedup_key) WHERE dedup_key IS NOT NULL DO NOTHING\n                RETURNING id\n                "
            ),
            {"o": str(org_id), "t": event_type, "p": json.dumps(payload or {}), "d": dedup_key},
        )
    ).scalar()
    return row


async def drain_events(
    db: AsyncSession, org_id: uuid.UUID, *, limit: int = 50
) -> list[dict[str, Any]]:
    await db.execute(
        text(
            f"\n            UPDATE crm.agent_events\n            SET status='dead_letter',\n                leased_until=NULL,\n                last_error='max attempts exceeded',\n                attempt_history = (\n                  SELECT COALESCE(jsonb_agg(value ORDER BY ord), '[]'::jsonb)\n                  FROM (\n                    SELECT value, ord\n                    FROM jsonb_array_elements(\n                      COALESCE(attempt_history, '[]'::jsonb)\n                      || jsonb_build_array(\n                           jsonb_build_object(\n                             'n', attempts,\n                             'at', now(),\n                             'error', 'max attempts exceeded',\n                             'visible_at', NULL\n                           )\n                         )\n                    ) WITH ORDINALITY AS t(value, ord)\n                    ORDER BY ord DESC\n                    LIMIT {OUTBOX_MAX_ATTEMPTS}\n                  ) newest\n                )\n            WHERE org_id=:o\n              AND status='leased'\n              AND leased_until < now()\n              AND attempts >= {OUTBOX_MAX_ATTEMPTS}\n            "
        ),
        {"o": str(org_id)},
    )
    rows = (
        (
            await db.execute(
                text(
                    f"\n                UPDATE crm.agent_events e\n                SET status='leased',\n                    claimed_at=now(),\n                    leased_until=now() + make_interval(secs => {OUTBOX_LEASE_SECONDS}),\n                    attempts=attempts+1\n                WHERE e.id IN (\n                    SELECT id FROM crm.agent_events\n                    WHERE org_id=:o\n                      AND (status='pending' OR (status='leased' AND leased_until < now()))\n                      AND (visible_at IS NULL OR visible_at <= now())\n                      AND attempts < {OUTBOX_MAX_ATTEMPTS}\n                    ORDER BY created_at\n                    FOR UPDATE SKIP LOCKED\n                    LIMIT :k\n                )\n                RETURNING id, event_type, payload, attempts, leased_until\n                "
                ),
                {"o": str(org_id), "k": limit},
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def complete_event(
    db: AsyncSession, org_id: uuid.UUID, event_id: uuid.UUID, *, attempts: int
) -> bool:
    row = (
        await db.execute(
            text(
                "\n                UPDATE crm.agent_events\n                SET status='delivered',\n                    delivered_at=now(),\n                    leased_until=NULL\n                WHERE id=:id AND org_id=:o AND status='leased' AND attempts=:attempts\n                RETURNING id\n                "
            ),
            {"id": str(event_id), "o": str(org_id), "attempts": attempts},
        )
    ).scalar()
    return row is not None


async def fail_event(
    db: AsyncSession, org_id: uuid.UUID, event_id: uuid.UUID, error: str, *, attempts: int
) -> str:
    if attempts >= OUTBOX_MAX_ATTEMPTS:
        row = (
            await db.execute(
                text(
                    f"\n                    UPDATE crm.agent_events\n                    SET status='dead_letter',\n                        leased_until=NULL,\n                        last_error=CAST(:error AS text),\n                        attempt_history = (\n                          SELECT COALESCE(jsonb_agg(value ORDER BY ord), '[]'::jsonb)\n                          FROM (\n                            SELECT value, ord\n                            FROM jsonb_array_elements(\n                              COALESCE(attempt_history, '[]'::jsonb)\n                              || jsonb_build_array(\n                                   jsonb_build_object(\n                                     'n', attempts,\n                                     'at', now(),\n                                     'error', CAST(:error AS text),\n                                     'visible_at', NULL\n                                   )\n                                 )\n                            ) WITH ORDINALITY AS t(value, ord)\n                            ORDER BY ord DESC\n                            LIMIT {OUTBOX_MAX_ATTEMPTS}\n                          ) newest\n                        )\n                    WHERE id=:id AND org_id=:o AND status='leased' AND attempts=:attempts\n                    RETURNING status\n                    "
                ),
                {"id": str(event_id), "o": str(org_id), "attempts": attempts, "error": error},
            )
        ).scalar()
        return "dead_letter" if row else "stale"
    backoff = 2 ** max(attempts - 1, 0)
    row = (
        await db.execute(
            text(
                f"\n                UPDATE crm.agent_events\n                SET status='pending',\n                    leased_until=NULL,\n                    visible_at=now() + make_interval(secs => :backoff),\n                    last_error=CAST(:error AS text),\n                    attempt_history = (\n                      SELECT COALESCE(jsonb_agg(value ORDER BY ord), '[]'::jsonb)\n                      FROM (\n                        SELECT value, ord\n                        FROM jsonb_array_elements(\n                          COALESCE(attempt_history, '[]'::jsonb)\n                          || jsonb_build_array(\n                               jsonb_build_object(\n                                 'n', attempts,\n                                 'at', now(),\n                                 'error', CAST(:error AS text),\n                                 'visible_at', now() + make_interval(secs => :backoff)\n                               )\n                             )\n                        ) WITH ORDINALITY AS t(value, ord)\n                        ORDER BY ord DESC\n                        LIMIT {OUTBOX_MAX_ATTEMPTS}\n                      ) newest\n                    )\n                WHERE id=:id AND org_id=:o AND status='leased' AND attempts=:attempts\n                RETURNING status\n                "
            ),
            {
                "id": str(event_id),
                "o": str(org_id),
                "attempts": attempts,
                "error": error,
                "backoff": backoff,
            },
        )
    ).scalar()
    return "retry" if row else "stale"


async def create_goal(
    db: AsyncSession, org_id: uuid.UUID, *, contact_id: uuid.UUID, goal: str, deadline_days: int = 5
) -> uuid.UUID:
    now = datetime.now(timezone.utc)
    row = (
        await db.execute(
            text(
                "\n                INSERT INTO crm.agent_goals (org_id, contact_id, goal, status, step, state,\n                                             next_run_at, deadline)\n                VALUES (:o, :c, :g, 'active', 0, CAST(:s AS jsonb), :nr, :dl)\n                RETURNING id\n                "
            ),
            {
                "o": str(org_id),
                "c": str(contact_id),
                "g": goal,
                "s": json.dumps({"history": []}),
                "nr": now,
                "dl": now + timedelta(days=deadline_days),
            },
        )
    ).scalar()
    return row


def _decide_next(ctx: dict[str, Any], deadline_passed: bool) -> dict[str, str]:
    sig = ctx.get("signals", {}) or {}
    if sig.get("has_booking"):
        return {"action": "done", "reason": "Lead is booked - goal reached."}
    if deadline_passed:
        return {
            "action": "escalate",
            "reason": "Deadline passed without a booking - hand to a human.",
        }
    if int(sig.get("inbound", 0) or 0) > int(sig.get("outbound", 0) or 0):
        return {"action": "review_inquiry", "reason": "An inbound message is waiting for review."}
    return {"action": "wait", "reason": "Waiting for a response or a booking."}


async def run_goal_step(db: AsyncSession, goal_id: uuid.UUID) -> dict[str, Any]:
    g = (
        (await db.execute(text("SELECT * FROM crm.agent_goals WHERE id=:i"), {"i": str(goal_id)}))
        .mappings()
        .first()
    )
    if not g:
        return {"error": "goal not found"}
    if g["status"] != "active":
        return {"status": g["status"], "step": g["step"], "note": "loop not active"}
    org_id = g["org_id"]
    now = datetime.now(timezone.utc)
    deadline = g["deadline"]
    deadline_passed = bool(deadline and deadline <= now)
    ctx = (
        await build_contact_context(db, g["contact_id"], allowed_org_ids={org_id})
        if g["contact_id"]
        else None
    )
    if ctx is None:
        ctx = {"signals": {}}
    decision = _decide_next(ctx, deadline_passed)
    step = int(g["step"]) + 1
    state = g["state"] or {"history": []}
    history = state.get("history", [])
    history.append(
        {
            "step": step,
            "at": now.isoformat(),
            "action": decision["action"],
            "reason": decision["reason"],
            "observed": ctx.get("signals", {}),
            "dry_run": True,
        }
    )
    state["history"] = history
    new_status = "active"
    if decision["action"] == "done":
        new_status = "done"
    elif decision["action"] == "escalate" or step >= MAX_STEPS:
        new_status = "escalated"
    next_run = now + timedelta(days=1) if new_status == "active" else None
    await db.execute(
        text(
            "UPDATE crm.agent_goals SET step=:st, state=CAST(:s AS jsonb), status=:status, next_run_at=:nr, updated_at=now() WHERE id=:i"
        ),
        {
            "st": step,
            "s": json.dumps(state),
            "status": new_status,
            "nr": next_run,
            "i": str(goal_id),
        },
    )
    if new_status == "escalated":
        await emit_event(
            db,
            org_id,
            "goal_escalated",
            {
                "goal_id": str(goal_id),
                "contact_id": str(g["contact_id"]) if g["contact_id"] else None,
                "step": step,
            },
            dedup_key=f"goal_escalated:{goal_id}",
        )
        await post_agent_notice(
            db,
            org_id=org_id,
            channel="ai-proposals",
            author="agent:lead",
            author_name="Lead Agent",
            body=f"⚠️ Goal stuck after {step} steps - escalating to a human. Goal: {g['goal']}",
            meta={"goal_id": str(goal_id), "escalation": True},
        )
    await db.flush()
    return {
        "step": step,
        "action": decision["action"],
        "reason": decision["reason"],
        "status": new_status,
    }
