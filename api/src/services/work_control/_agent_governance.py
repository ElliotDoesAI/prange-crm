from __future__ import annotations
from src.core.config import settings as product_settings
import uuid
from typing import Any
from sqlalchemy import text
from src.core.models.agent_governance import AgentActionLog, AgentProposal
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.scope import Scope
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.agent_chat_notifier import post_agent_notice
from src.services.agent_context import build_contact_context
from src.services.agent_governance import (
    apply_proposal,
    reject_proposal,
    serialize_log,
    serialize_proposal,
)
from src.services.agent_lead import plan_next_action
from src.services.agent_pipeline import propose_reengagements


class AgentGovernance:
    DECIDE_AUTHORITY_DETAIL = "owner or admin authority required to decide agent proposals"

    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def acting_scope(self) -> set[uuid.UUID]:
        rows = (
            (
                await self.db.execute(
                    text("SELECT id FROM crm.organizations WHERE id=:o OR parent_org_id=:o"),
                    {"o": str(self.scope.organization_id)},
                )
            )
            .scalars()
            .all()
        )
        return {self.scope.organization_id, *rows}

    async def list_proposals(self, *, status: str | None, limit: int) -> dict[str, Any]:
        stmt = self.scope.select(AgentProposal)
        if status:
            stmt = stmt.where(AgentProposal.status == status)
        stmt = stmt.order_by(AgentProposal.created_at.desc()).limit(limit)
        rows = (await self.db.execute(stmt)).scalars().all()
        return {"proposals": [serialize_proposal(row) for row in rows]}

    async def contact_context(self, contact_id: uuid.UUID) -> dict[str, Any]:
        doc = await build_contact_context(
            self.db, contact_id, allowed_org_ids=await self.acting_scope()
        )
        if doc is None:
            raise NotFound("contact not found")
        return doc

    async def lead_score(self, contact_id: uuid.UUID) -> dict[str, Any]:
        from src.services.lead_scoring import score_from_context

        return score_from_context(await self.contact_context(contact_id))

    async def audit_log(self, *, limit: int, agent: str | None) -> dict[str, Any]:
        stmt = self.scope.select(AgentActionLog)
        if agent:
            stmt = stmt.where(AgentActionLog.agent == agent)
        stmt = stmt.order_by(AgentActionLog.seq.desc()).limit(limit)
        rows = (await self.db.execute(stmt)).scalars().all()
        return {"entries": [serialize_log(row) for row in rows]}

    async def _get_proposal(self, proposal_id: uuid.UUID) -> AgentProposal:
        stmt = self.scope.select(AgentProposal).where(AgentProposal.id == proposal_id)
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise NotFound("proposal not found")
        return row

    async def _require_pending_decide(self, proposal: AgentProposal) -> None:
        if self.scope.viewer.restricts_assigned_data:
            raise Forbidden("restricted principals cannot decide proposals")
        if self.scope.viewer.role not in ADMIN_MEMBER_ROLES:
            raise Forbidden(self.DECIDE_AUTHORITY_DETAIL)
        if proposal.status != "pending":
            raise Conflict("proposal is not pending")
        expires_at = proposal.expires_at
        if expires_at is not None:
            from datetime import datetime, timezone

            if getattr(expires_at, "tzinfo", None) is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                raise Conflict("proposal expired")

    async def _confirm_in_thread(self, proposal: AgentProposal, body: str) -> None:
        if not proposal.team_channel or not proposal.team_message_id:
            return
        await post_agent_notice(
            self.db,
            org_id=proposal.org_id,
            channel=proposal.team_channel,
            author="system",
            author_name=f"{product_settings.app_name}",
            body=body,
            thread_root_id=proposal.team_message_id,
            meta={"proposal_id": str(proposal.id), "decision": True},
        )

    @staticmethod
    def _fmt_amount(value: float | int | None) -> str:
        if value is None:
            return "unlimited"
        number = float(value)
        return str(int(number)) if number.is_integer() else f"{number:g}"

    async def _require_spend_cap(self, proposal: AgentProposal) -> None:
        from src.services.agent_budget import proposal_spend, spend_decision

        decision = await spend_decision(
            self.db,
            self.scope.organization_id,
            requested=proposal_spend(proposal.payload, getattr(proposal, "provenance", None)),
        )
        if not decision["allowed"]:
            raise Forbidden(
                f"agent proposal spend cap exceeded: limit {self._fmt_amount(decision['limit'])}, already approved today {self._fmt_amount(decision['used'])}, this proposal {self._fmt_amount(decision['requested'])}"
            )

    async def approve(
        self,
        proposal_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        email: str | None,
        version: int | None = None,
    ) -> dict[str, Any]:
        proposal = await self._get_proposal(proposal_id)
        await self._require_pending_decide(proposal)
        await self._require_spend_cap(proposal)
        try:
            result = await apply_proposal(
                self.db, proposal, decided_by=f"user:{user_id}", version=version
            )
        except Exception as exc:
            if proposal.kind != "field_write":
                raise
            await self.db.refresh(proposal)
            return {
                "ok": False,
                "status": proposal.status,
                "result": proposal.applied_result or {"error": str(exc)[:300]},
                "proposal": serialize_proposal(proposal),
            }
        await self._confirm_in_thread(proposal, f"✅ Approved by {email or 'you'} - applied.")
        return {
            "ok": True,
            "status": proposal.status,
            "result": result,
            "proposal": serialize_proposal(proposal),
        }

    async def reject(
        self, proposal_id: uuid.UUID, *, user_id: uuid.UUID, email: str | None, reason: str | None
    ) -> dict[str, Any]:
        proposal = await self._get_proposal(proposal_id)
        await self._require_pending_decide(proposal)
        await reject_proposal(self.db, proposal, decided_by=f"user:{user_id}", reason=reason)
        await self._confirm_in_thread(proposal, f"❌ Rejected by {email or 'you'}.")
        return {"ok": True, "status": proposal.status, "proposal": serialize_proposal(proposal)}

    async def scan_reengagements(self, *, days: int, limit: int) -> dict[str, Any]:
        props = await propose_reengagements(
            self.db, self.scope.organization_id, days=days, limit=limit
        )
        return {"created": len(props), "proposals": [serialize_proposal(row) for row in props]}

    async def lead_plan(self, contact_id: uuid.UUID) -> dict[str, Any]:
        scope = await self.acting_scope()
        corg = (
            await self.db.execute(
                text("SELECT org_id FROM crm.contacts WHERE id=:c"), {"c": str(contact_id)}
            )
        ).scalar()
        if not corg or uuid.UUID(str(corg)) not in scope:
            raise NotFound("contact not found")
        prop = await plan_next_action(self.db, uuid.UUID(str(corg)), contact_id)
        if prop is None:
            raise InvalidInput("could not plan (no context or LLM unavailable)")
        return serialize_proposal(prop)

    async def create_goal(
        self, *, contact_id: uuid.UUID, goal: str, deadline_days: int
    ) -> dict[str, Any]:
        from src.services.agent_runtime import create_goal

        scope = await self.acting_scope()
        corg = (
            await self.db.execute(
                text("SELECT org_id FROM crm.contacts WHERE id=:c"), {"c": str(contact_id)}
            )
        ).scalar()
        if not corg or uuid.UUID(str(corg)) not in scope:
            raise NotFound("contact not found")
        gid = await create_goal(
            self.db,
            uuid.UUID(str(corg)),
            contact_id=contact_id,
            goal=goal,
            deadline_days=deadline_days,
        )
        return {"goal_id": str(gid)}

    async def list_goals(self, *, status: str | None) -> dict[str, Any]:
        scope = await self.acting_scope()
        rows = (
            (
                await self.db.execute(
                    text(
                        "SELECT id, org_id, contact_id, goal, status, step, next_run_at, deadline, updated_at FROM crm.agent_goals WHERE org_id = ANY(:orgs) "
                        + ("AND status=:st " if status else "")
                        + "ORDER BY updated_at DESC LIMIT 100"
                    ),
                    {"orgs": [str(oid) for oid in scope], **({"st": status} if status else {})},
                )
            )
            .mappings()
            .all()
        )
        return {
            "goals": [
                dict(row)
                | {
                    "id": str(row["id"]),
                    "contact_id": str(row["contact_id"]) if row["contact_id"] else None,
                    "org_id": str(row["org_id"]),
                    "next_run_at": row["next_run_at"].isoformat() if row["next_run_at"] else None,
                    "deadline": row["deadline"].isoformat() if row["deadline"] else None,
                    "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
                }
                for row in rows
            ]
        }

    async def step_goal(self, goal_id: uuid.UUID) -> dict[str, Any]:
        from src.services.agent_runtime import run_goal_step

        scope = await self.acting_scope()
        gorg = (
            await self.db.execute(
                text("SELECT org_id FROM crm.agent_goals WHERE id=:g"), {"g": str(goal_id)}
            )
        ).scalar()
        if not gorg or uuid.UUID(str(gorg)) not in scope:
            raise NotFound("goal not found")
        return await run_goal_step(self.db, goal_id)
