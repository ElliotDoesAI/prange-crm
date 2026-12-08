from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require
from src.routes._http import bind_scope, http_errors
from src.services.work_control import agent_governance as agent_governance_app

router = APIRouter(prefix="/agent", tags=["Agent Governance"])


@router.get("/proposals")
async def list_proposals(
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).list_proposals(
            status=status, limit=limit
        )


@router.get("/context/{contact_id}")
async def contact_context(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).contact_context(contact_id)


@router.get("/lead-score/{contact_id}")
async def lead_score(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).lead_score(contact_id)


@router.get("/audit-log")
async def audit_log(
    limit: int = Query(100, ge=1, le=500),
    agent: str | None = Query(None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).audit_log(limit=limit, agent=agent)


class ApproveBody(BaseModel):
    version: int | None = None


@router.post("/proposals/{proposal_id}/approve")
async def approve(
    proposal_id: uuid.UUID,
    body: ApproveBody | None = None,
    org: OrgContext = Depends(require("agents", "edit")),
    db: AsyncSession = Depends(get_db),
):
    _ = body
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).approve(
            proposal_id, user_id=org.user.user_id, email=org.user.email
        )


class ScanBody(BaseModel):
    days: int = 21
    limit: int = 25


@router.post("/pipeline/scan-reengagements")
async def scan_reengagements(
    body: ScanBody | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    payload = body or ScanBody()
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).scan_reengagements(
            days=payload.days, limit=payload.limit
        )


@router.post("/lead/plan/{contact_id}")
async def lead_plan(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).lead_plan(contact_id)


class GoalBody(BaseModel):
    contact_id: uuid.UUID
    goal: str
    deadline_days: int = 5


@router.post("/goals", status_code=201)
async def create_goal_route(
    body: GoalBody, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).create_goal(
            contact_id=body.contact_id, goal=body.goal, deadline_days=body.deadline_days
        )


@router.get("/goals")
async def list_goals(
    status: str | None = Query(None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).list_goals(status=status)


@router.post("/goals/{goal_id}/step")
async def step_goal_route(
    goal_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).step_goal(goal_id)


class RejectBody(BaseModel):
    reason: str | None = None


@router.post("/proposals/{proposal_id}/reject")
async def reject(
    proposal_id: uuid.UUID,
    body: RejectBody | None = None,
    org: OrgContext = Depends(require("agents", "edit")),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await agent_governance_app(bind_scope(db, org)).reject(
            proposal_id,
            user_id=org.user.user_id,
            email=org.user.email,
            reason=body.reason if body else None,
        )


enforce_module(router, "agents")
