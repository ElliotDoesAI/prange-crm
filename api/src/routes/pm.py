from __future__ import annotations
import uuid
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.models.pm import PM_TASK_PRIORITIES, PM_TASK_STATES, PmTask
from src.core.permissions import enforce_module
from src.core.principals import AdapterGrant, audit_actor_id_of, record_actor_string
from src.core.scope import Viewer
from src.core.scoping import ORG_TYPE_PLATFORM, org_type_of
from src.routes._http import bind_scope, http_errors
from src.services import pm as pm_svc
from src.services.work_control import pm as pm_app
from src.services.work_control import pm_ticket_tasks as pm_ticket_tasks_app
from src.services.work_control._pm import (
    get_task_entity,
)

router = APIRouter(prefix="/pm", tags=["PM board"])


def _actor(org: OrgContext) -> str:
    return record_actor_string(org)


def _assignee_scope(org: OrgContext) -> tuple[bool, uuid.UUID]:
    viewer = Viewer.of(org)
    restricts = viewer.restricts_assigned_data
    return (restricts, viewer.assignment_user_id)


def _require_platform_persona(org: OrgContext) -> None:
    if org.member is None or org.member.is_client or org_type_of(org.org) != ORG_TYPE_PLATFORM:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The work-item board is platform-only")


async def require_platform_org(org: OrgContext = Depends(get_current_org)) -> OrgContext:
    _require_platform_persona(org)
    return org


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    kind: str = "ticket"
    parent_id: uuid.UUID | None = None
    state: str = "ready"
    priority: str = "none"
    assignee_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    label_ids: list[uuid.UUID] | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    state: str | None = None
    priority: str | None = None
    assignee_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    position: float | None = None
    label_ids: list[uuid.UUID] | None = None


class LabelCreate(BaseModel):
    name: str
    color: str = "#6B7280"


class TriageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["accept", "rework", "reject"]
    reason: str = Field(min_length=1, max_length=8000)
    idempotency_key: str = Field(min_length=1, max_length=200)


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    body: str
    task_id: uuid.UUID | None = None


TRIAGE_OPERATOR_403 = "Task triage requires a platform admin"
DELETE_OPERATOR_403 = "Task deletion requires a platform admin"
FEEDBACK_AUTHOR_403 = "Filing feedback requires a platform member"
FEEDBACK_READER_403 = "Reading feedback requires a platform admin"


def _require_elevated_human(org: OrgContext, message: str) -> None:
    if isinstance(getattr(org, "membership_evidence", None), AdapterGrant):
        raise HTTPException(status.HTTP_403_FORBIDDEN, message)
    member = org.member
    if member is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, message)
    if (
        member.is_client
        or member.role not in ADMIN_MEMBER_ROLES
        or org_type_of(org.org) != ORG_TYPE_PLATFORM
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, message)


def _require_triage_operator(org: OrgContext) -> None:
    _require_elevated_human(org, TRIAGE_OPERATOR_403)


def _require_delete_operator(org: OrgContext) -> None:
    _require_elevated_human(org, DELETE_OPERATOR_403)


def _require_feedback_author(org: OrgContext) -> None:
    if isinstance(getattr(org, "membership_evidence", None), AdapterGrant):
        raise HTTPException(status.HTTP_403_FORBIDDEN, FEEDBACK_AUTHOR_403)
    member = org.member
    if member is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, FEEDBACK_AUTHOR_403)
    if member.is_client or org_type_of(org.org) != ORG_TYPE_PLATFORM:
        raise HTTPException(status.HTTP_403_FORBIDDEN, FEEDBACK_AUTHOR_403)


def _require_feedback_reader(org: OrgContext) -> None:
    _require_elevated_human(org, FEEDBACK_READER_403)


async def _get_task(
    db: AsyncSession, org_id: uuid.UUID, task_id: uuid.UUID, *, for_update: bool = False
) -> PmTask:
    with http_errors():
        return await get_task_entity(db, org_id, task_id, for_update=for_update)


def _enforce_description_limit(description: str | None, *, stored: str | None = None) -> None:
    detail = pm_svc.description_limit_violation(description, stored=stored)
    if detail:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail)


def _ticket_tasks(db: AsyncSession, org: OrgContext):
    restricts, actor_id = _assignee_scope(org)
    return pm_ticket_tasks_app(
        db,
        org_id=org.org.id,
        user_id=audit_actor_id_of(org),
        actor=_actor(org),
        impersonating=bool(getattr(org, "impersonating", False)),
        envelope=org,
        restricts_assigned_data=restricts,
        actor_id=actor_id,
    )


@router.get("/board")
async def get_board(
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await _ticket_tasks(db, org).board()


@router.get("/tasks")
async def list_tasks(
    state: str | None = Query(None),
    assignee: uuid.UUID | None = Query(None),
    label: uuid.UUID | None = Query(None),
    priority: str | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await _ticket_tasks(db, org).list_tasks(
            state=state,
            assignee=assignee,
            label=label,
            priority=priority,
            q=q,
            limit=limit,
        )


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: uuid.UUID,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await _ticket_tasks(db, org).get_task(
            task_id,
            task_loader=_get_task,
        )


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreate,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await _ticket_tasks(db, org).create_task(
            body,
            enforce_description=_enforce_description_limit,
        )


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
    x_ticket_revision: str | None = Header(default=None, alias="X-Ticket-Revision"),
):
    with http_errors():
        return await _ticket_tasks(db, org).update_task(
            task_id,
            body,
            revision=x_ticket_revision,
            task_loader=_get_task,
            enforce_description=_enforce_description_limit,
        )


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: uuid.UUID,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_delete_operator(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).delete_task(task_id, task_loader=_get_task)


@router.post("/tasks/{task_id}/triage", status_code=status.HTTP_201_CREATED)
async def create_triage(
    task_id: uuid.UUID,
    body: TriageCreate,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_triage_operator(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).create_triage(
            task_id,
            outcome=body.outcome,
            reason=body.reason,
            idempotency_key=body.idempotency_key,
            task_loader=_get_task,
        )


@router.get("/tasks/{task_id}/triage")
async def list_triage(
    task_id: uuid.UUID,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_triage_operator(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).list_triage(task_id, task_loader=_get_task)


@router.get("/labels")
async def list_labels(
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await _ticket_tasks(db, org).list_labels()


@router.post("/labels", status_code=status.HTTP_201_CREATED)
async def create_label(
    body: LabelCreate,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    with http_errors():
        return await pm_app(bind_scope(db, org)).create_label(name=body.name, color=body.color)


@router.delete("/labels/{label_id}")
async def delete_label(
    label_id: uuid.UUID,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await pm_app(bind_scope(db, org)).delete_label(label_id)


@router.get("/meta", dependencies=[Depends(require_platform_org)])
async def board_meta():
    return {"states": list(PM_TASK_STATES), "priorities": list(PM_TASK_PRIORITIES)}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def create_feedback(
    body: FeedbackCreate,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_feedback_author(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).create_feedback(
            kind=body.kind, body=body.body, task_id=body.task_id, task_loader=_get_task
        )


@router.get("/feedback")
async def list_feedback(
    task_id: uuid.UUID | None = Query(None),
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_feedback_reader(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).list_feedback(
            task_id=task_id, task_loader=_get_task
        )


@router.get("/feedback/{feedback_id}")
async def get_feedback(
    feedback_id: uuid.UUID,
    org: OrgContext = Depends(require_platform_org),
    db: AsyncSession = Depends(get_db),
):
    _require_feedback_reader(org)
    with http_errors():
        return await pm_app(bind_scope(db, org)).get_feedback(feedback_id)


enforce_module(router, "tasks")
