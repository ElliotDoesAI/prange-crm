from __future__ import annotations
import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.agent_governance import AgentActionLog, AgentProposal
from src.core.models.crm import Contact, Opportunity
from src.services._errors import Conflict, NotFound
from src.services.agent_chat_notifier import post_agent_notice

log = logging.getLogger(__name__)
ALLOWED_CONTACT_FIELDS = {"first_name", "last_name", "phone", "email", "company", "source", "notes"}
DEFAULT_PROPOSAL_CHANNEL = "ai-proposals"
PROPOSAL_TTL = timedelta(hours=24)


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))


async def log_action(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    agent: str,
    action_type: str,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    input: dict | None = None,
    reasoning: str | None = None,
    tool_calls: list | None = None,
    output: dict | None = None,
    risk: str = "low",
    status: str = "logged",
    approval: dict | None = None,
    actor: str | None = None,
) -> AgentActionLog:
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"crm.agent_action_log:{org_id}"},
    )
    prev_hash = (
        await db.execute(
            text("SELECT hash FROM crm.agent_action_log WHERE org_id=:o ORDER BY seq DESC LIMIT 1"),
            {"o": str(org_id)},
        )
    ).scalar()
    hashed_ts = datetime.now(timezone.utc)
    content = {
        "prev": prev_hash or "",
        "org_id": str(org_id),
        "agent": agent,
        "action_type": action_type,
        "target_id": str(target_id) if target_id else None,
        "input": input or {},
        "reasoning": reasoning,
        "tool_calls": tool_calls or [],
        "output": output or {},
        "risk": risk,
        "status": status,
        "actor": actor,
        "ts": hashed_ts.isoformat(),
    }
    row_hash = hashlib.sha256(_canonical(content).encode()).hexdigest()
    row = AgentActionLog(
        org_id=org_id,
        agent=agent,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        input=input or {},
        reasoning=reasoning,
        tool_calls=tool_calls or [],
        output=output or {},
        risk=risk,
        status=status,
        approval=approval,
        actor=actor,
        prev_hash=prev_hash,
        hash=row_hash,
        content_ts=hashed_ts,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row


def _proposal_card(p: AgentProposal) -> dict[str, Any]:
    fields: list[dict] = []
    if p.kind == "field_write":
        for k, v in (p.payload.get("fields") or {}).items():
            fields.append({"short": True, "title": k, "value": str(v)})
        for k, v in (p.payload.get("custom") or {}).items():
            fields.append({"short": True, "title": k, "value": str(v)})
    elif p.kind == "stage_move":
        fields.append(
            {
                "short": True,
                "title": "To stage",
                "value": str(p.payload.get("to_stage_name") or p.payload.get("to_stage_id")),
            }
        )
    src = p.provenance.get("source") or p.provenance.get("source_id")
    if src:
        fields.append({"short": False, "title": "Source", "value": str(src)})
    return {
        "fallback": p.title or "Agent proposal",
        "color": "#7C3AED",
        "title": f"🤖 Proposal: {p.title or p.kind}",
        "text": (p.summary or "") + "\n\n_Watch-only - Approve or Reject below._",
        "fields": fields,
    }


def _build_target_snapshot(
    *,
    kind: str,
    target_type: str | None,
    target_id: uuid.UUID | None,
    payload: dict | None,
    contact: Any | None = None,
) -> dict[str, Any] | None:
    if kind == "field_write":
        if contact is None:
            return None
        snap: dict[str, Any] = {key: getattr(contact, key, None) for key in ALLOWED_CONTACT_FIELDS}
        named = (payload or {}).get("custom") or {}
        custom = dict(getattr(contact, "custom", None) or {})
        snap["custom"] = {key: custom.get(key) for key in named}
        return snap
    return {"target_type": target_type, "target_id": str(target_id) if target_id else None}


async def create_proposal(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    agent: str,
    kind: str,
    title: str,
    summary: str,
    payload: dict,
    provenance: dict | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    risk: str = "low",
    channel: str = DEFAULT_PROPOSAL_CHANNEL,
) -> AgentProposal:
    contact = None
    if kind == "field_write" and target_id is not None:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == target_id, Contact.org_id == org_id)
            )
        ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    prop = AgentProposal(
        org_id=org_id,
        agent=agent,
        kind=kind,
        target_type=target_type,
        target_id=target_id,
        title=title,
        summary=summary,
        payload=payload,
        provenance=provenance or {},
        version=1,
        expires_at=now + PROPOSAL_TTL,
        target_snapshot=_build_target_snapshot(
            kind=kind,
            target_type=target_type,
            target_id=target_id,
            payload=payload,
            contact=contact,
        ),
        risk=risk,
        team_channel=channel,
        status="pending",
    )
    db.add(prop)
    await db.flush()
    await db.refresh(prop)
    logrow = await log_action(
        db,
        org_id=org_id,
        agent=agent,
        action_type=f"propose_{kind}",
        target_type=target_type,
        target_id=target_id,
        input=payload,
        reasoning=summary,
        output={"proposal_id": str(prop.id)},
        risk=risk,
        status="proposed",
        actor=agent,
    )
    prop.log_id = logrow.id
    prop.team_message_id = await post_agent_notice(
        db,
        org_id=org_id,
        channel=channel,
        author=agent,
        author_name=agent.split(":")[-1].title() if ":" in agent else agent,
        body=None,
        proposal_card=lambda: _proposal_card(prop),
        meta={"proposal_id": str(prop.id), "kind": kind, "actions": ["approve", "reject"]},
    )
    await db.flush()
    await db.refresh(prop)
    return prop


async def _reload_for_update(db: AsyncSession, proposal: AgentProposal) -> AgentProposal:
    stmt = (
        select(AgentProposal)
        .where(AgentProposal.id == proposal.id, AgentProposal.org_id == proposal.org_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("proposal not found")
    return row


def _guard_pending(row: AgentProposal) -> None:
    if row.status != "pending":
        raise Conflict(f"cannot decide a {row.status} proposal")


def _guard_expiry(row: AgentProposal) -> None:
    expires_at = getattr(row, "expires_at", None)
    if expires_at is None:
        return
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise Conflict("proposal has expired")


def _guard_version(row: AgentProposal, version: int | None) -> None:
    if version is None:
        return
    current = getattr(row, "version", 1)
    if int(current) != int(version):
        raise Conflict("proposal version is stale")


def _snapshot_pairs(snap: dict[str, Any]) -> list[tuple[str, Any]]:
    fields = snap.get("fields")
    custom = snap.get("custom")
    if isinstance(fields, dict) or isinstance(custom, dict):
        pairs: list[tuple[str, Any]] = []
        if isinstance(fields, dict):
            pairs.extend(fields.items())
        if isinstance(custom, dict):
            pairs.extend(custom.items())
        return pairs
    return [(key, value) for key, value in snap.items() if key not in {"target_type", "target_id"}]


def _live_contact_value(contact: Contact, key: str) -> Any:
    if key in ALLOWED_CONTACT_FIELDS:
        return getattr(contact, key, None)
    return (contact.custom or {}).get(key)


async def _guard_field_write_snapshot(db: AsyncSession, row: AgentProposal) -> None:
    if row.kind != "field_write":
        return
    snap = getattr(row, "target_snapshot", None)
    if not isinstance(snap, dict) or not snap:
        return
    if not row.target_id:
        raise Conflict("proposal target snapshot drifted")
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == row.target_id, Contact.org_id == row.org_id)
        )
    ).scalar_one_or_none()
    if contact is None:
        raise Conflict("proposal target snapshot drifted")
    for key, expected in _snapshot_pairs(snap):
        if _live_contact_value(contact, key) != expected:
            raise Conflict("proposal target snapshot drifted")


def _consume_version(row: AgentProposal) -> None:
    current = getattr(row, "version", None)
    row.version = 1 if current is None else int(current) + 1


async def _mark_terminal(
    db: AsyncSession,
    row: AgentProposal,
    status: str,
    decided_by: str,
    now: datetime,
    extra: dict[str, Any] | None = None,
) -> None:
    values: dict[str, Any] = {
        "status": status,
        "decided_by": decided_by,
        "decided_at": now,
        **(extra or {}),
    }
    _consume_version(row)
    for key, value in values.items():
        setattr(row, key, value)


async def _refresh_after_nested_rollback(db: AsyncSession, row: AgentProposal) -> None:
    db.expire_all()
    await db.refresh(row)


async def _apply_field_write(db: AsyncSession, p: AgentProposal) -> dict[str, Any]:
    if not p.target_id:
        raise ValueError("field_write proposal has no target contact")
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == p.target_id, Contact.org_id == p.org_id)
        )
    ).scalar_one_or_none()
    if contact is None:
        raise ValueError("contact not found")
    applied: dict[str, Any] = {"fields": {}, "custom": {}}
    for k, v in (p.payload.get("fields") or {}).items():
        if k in ALLOWED_CONTACT_FIELDS:
            setattr(contact, k, v)
            applied["fields"][k] = v
    custom = dict(contact.custom or {})
    for k, v in (p.payload.get("custom") or {}).items():
        custom[k] = v
        applied["custom"][k] = v
    if applied["custom"]:
        contact.custom = custom
    contact.updated_by = p.agent
    await db.flush()
    return {"contact_id": str(contact.id), "applied": applied}


async def _apply_stage_move(db: AsyncSession, p: AgentProposal) -> dict[str, Any]:
    opp_id = p.target_id or (
        uuid.UUID(p.payload["opportunity_id"]) if p.payload.get("opportunity_id") else None
    )
    if not opp_id:
        raise ValueError("stage_move proposal has no opportunity")
    opp = (
        await db.execute(
            select(Opportunity).where(Opportunity.id == opp_id, Opportunity.org_id == p.org_id)
        )
    ).scalar_one_or_none()
    if opp is None:
        raise ValueError("opportunity not found")
    to_stage = uuid.UUID(str(p.payload["to_stage_id"]))
    from_stage = opp.stage_id
    opp.stage_id = to_stage
    if hasattr(opp, "updated_by"):
        opp.updated_by = p.agent
    await db.flush()
    return {
        "opportunity_id": str(opp.id),
        "from_stage_id": str(from_stage),
        "to_stage_id": str(to_stage),
    }


async def _apply_lead_action(db: AsyncSession, p: AgentProposal) -> dict[str, Any]:
    action = p.payload.get("action", "wait")
    message = p.payload.get("message")
    result: dict[str, Any] = {
        "dry_run": True,
        "action": action,
        "message": message,
        "note": "Draft created for review",
    }
    if action in ("send_sms", "send_email") and message and p.target_id:
        from src.core.models.activity import Activity

        db.add(
            Activity(
                org_id=p.org_id,
                contact_id=p.target_id,
                kind="note",
                direction=None,
                body=message,
                actor=p.agent,
                meta={"suggestion": True, "lead_agent_draft": True, "channel": action},
            )
        )
        await db.flush()
        result["draft_logged"] = True
    return result


async def _apply_goal_step(db: AsyncSession, p: AgentProposal) -> dict[str, Any]:
    res = await _apply_lead_action(db, p)
    goal_id = (p.provenance or {}).get("goal_id")
    if goal_id:
        await db.execute(
            text(
                "UPDATE crm.agent_goals SET step=step+1, next_run_at=now(), updated_at=now() WHERE id=:g AND org_id=:o AND status='active'"
            ),
            {"g": str(goal_id), "o": str(p.org_id)},
        )
        await db.flush()
        res = {**res, "goal_advanced": str(goal_id)}
    return res


async def _apply_assign(db: AsyncSession, p: AgentProposal) -> dict[str, Any]:
    assign_to = (p.payload or {}).get("assign_to")
    if not p.target_id or not assign_to:
        raise ValueError("assign proposal missing target/assignee")
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == p.target_id, Contact.org_id == p.org_id)
        )
    ).scalar_one_or_none()
    if contact is None:
        raise ValueError("contact not found")
    contact.assigned_to = uuid.UUID(str(assign_to))
    if hasattr(contact, "updated_by"):
        contact.updated_by = p.agent
    await db.flush()
    return {"contact_id": str(contact.id), "assigned_to": str(assign_to)}


_APPLIERS = {
    "field_write": _apply_field_write,
    "stage_move": _apply_stage_move,
    "lead_action": _apply_lead_action,
    "goal_step": _apply_goal_step,
    "assign": _apply_assign,
}


def register_applier(kind: str, applier) -> None:
    _APPLIERS[kind] = applier


async def apply_proposal(
    db: AsyncSession, proposal: AgentProposal, *, decided_by: str, version: int | None = None
) -> dict[str, Any]:
    locked = await _reload_for_update(db, proposal)
    _guard_pending(locked)
    _guard_expiry(locked)
    _guard_version(locked, version)
    await _guard_field_write_snapshot(db, locked)
    applier = _APPLIERS.get(locked.kind)
    now = datetime.now(UTC)
    if applier is None:
        await _mark_terminal(db, locked, "approved", decided_by, now)
        await log_action(
            db,
            org_id=locked.org_id,
            agent=locked.agent,
            action_type=f"approve_{locked.kind}",
            target_type=locked.target_type,
            target_id=locked.target_id,
            input=locked.payload,
            output={"note": "no applier wired"},
            status="approved",
            approval={"by": decided_by, "at": now.isoformat()},
            actor=decided_by,
        )
        await db.flush()
        return {"approved": True, "applied": False, "reason": "no applier for kind"}
    if locked.kind == "field_write":
        try:
            async with db.begin_nested():
                result = await applier(db, locked)
        except Exception as exc:
            await _refresh_after_nested_rollback(db, locked)
            await _mark_terminal(
                db,
                locked,
                "failed",
                decided_by,
                now,
                extra={"applied_result": {"error": str(exc)[:300]}},
            )
            await log_action(
                db,
                org_id=locked.org_id,
                agent=locked.agent,
                action_type="apply_field_write_failed",
                target_type=locked.target_type,
                target_id=locked.target_id,
                input=locked.payload,
                output={"error": str(exc)[:300]},
                status="blocked",
                actor=decided_by,
            )
            await db.flush()
            return {"status": "failed", "applied": False, "error": str(exc)[:300]}
        await _mark_terminal(
            db, locked, "applied", decided_by, now, extra={"applied_result": result}
        )
        await log_action(
            db,
            org_id=locked.org_id,
            agent=locked.agent,
            action_type="apply_field_write",
            target_type=locked.target_type,
            target_id=locked.target_id,
            input=locked.payload,
            output=result,
            risk=locked.risk,
            status="applied",
            approval={"by": decided_by, "at": now.isoformat()},
            actor=decided_by,
        )
        await db.flush()
        return result
    try:
        result = await applier(db, locked)
        await _mark_terminal(
            db, locked, "applied", decided_by, now, extra={"applied_result": result}
        )
        await log_action(
            db,
            org_id=locked.org_id,
            agent=locked.agent,
            action_type=f"apply_{locked.kind}",
            target_type=locked.target_type,
            target_id=locked.target_id,
            input=locked.payload,
            output=result,
            risk=locked.risk,
            status="applied",
            approval={"by": decided_by, "at": now.isoformat()},
            actor=decided_by,
        )
        await db.flush()
        return result
    except Exception as exc:
        locked.status = "failed"
        locked.applied_result = {"error": str(exc)[:300]}
        await log_action(
            db,
            org_id=locked.org_id,
            agent=locked.agent,
            action_type=f"apply_{locked.kind}_failed",
            target_type=locked.target_type,
            target_id=locked.target_id,
            input=locked.payload,
            output={"error": str(exc)[:300]},
            status="blocked",
            actor=decided_by,
        )
        await db.flush()
        raise


async def reject_proposal(
    db: AsyncSession, proposal: AgentProposal, *, decided_by: str, reason: str | None = None
) -> None:
    locked = await _reload_for_update(db, proposal)
    _guard_pending(locked)
    now = datetime.now(UTC)
    extra = {"applied_result": {"reject_reason": reason}} if reason else None
    await _mark_terminal(db, locked, "rejected", decided_by, now, extra=extra)
    await log_action(
        db,
        org_id=locked.org_id,
        agent=locked.agent,
        action_type=f"reject_{locked.kind}",
        target_type=locked.target_type,
        target_id=locked.target_id,
        input=locked.payload,
        output={"reason": reason},
        status="rejected",
        approval={"by": decided_by, "at": now.isoformat()},
        actor=decided_by,
    )
    await db.flush()


def serialize_proposal(p: AgentProposal) -> dict[str, Any]:
    expires_at = p.expires_at
    return {
        "id": str(p.id),
        "agent": p.agent,
        "kind": p.kind,
        "target_type": p.target_type,
        "target_id": str(p.target_id) if p.target_id else None,
        "title": p.title,
        "summary": p.summary,
        "payload": p.payload,
        "provenance": p.provenance,
        "version": p.version,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "status": p.status,
        "risk": p.risk,
        "team_channel": p.team_channel,
        "team_message_id": str(p.team_message_id) if p.team_message_id else None,
        "decided_by": p.decided_by,
        "decided_at": p.decided_at.isoformat() if p.decided_at else None,
        "applied_result": p.applied_result,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def serialize_log(r: AgentActionLog) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "seq": r.seq,
        "agent": r.agent,
        "action_type": r.action_type,
        "target_type": r.target_type,
        "target_id": str(r.target_id) if r.target_id else None,
        "input": r.input,
        "reasoning": r.reasoning,
        "tool_calls": r.tool_calls,
        "output": r.output,
        "risk": r.risk,
        "status": r.status,
        "approval": r.approval,
        "actor": r.actor,
        "prev_hash": r.prev_hash,
        "hash": r.hash,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }
