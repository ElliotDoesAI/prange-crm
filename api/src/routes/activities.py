import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.activity import Activity
from src.routes._http import bind_scope, http_errors
from src.services.customer_relationships import activities as activity_app

router = APIRouter(prefix="/contacts", tags=["activities"])


class ActivityOut(BaseModel):
    id: uuid.UUID
    kind: str
    direction: str | None = None
    body: str
    meta: dict | None = None
    actor: str
    agent_name: str | None = None
    conversation_id: uuid.UUID | None = None
    created_at: datetime


class ActivityList(BaseModel):
    items: list[ActivityOut]


class NoteCreate(BaseModel):
    body: str = Field(min_length=1)


def _out(activity: Activity) -> ActivityOut:
    return ActivityOut(
        id=activity.id,
        kind=activity.kind,
        direction=activity.direction,
        body=activity.body,
        meta=activity.meta,
        actor=activity.actor,
        agent_name=None,
        conversation_id=activity.conversation_id,
        created_at=activity.created_at,
    )


@router.get("/{contact_id}/activities", response_model=ActivityList)
async def list_activities(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    before: datetime | None = Query(default=None, description="ISO cursor (created_at <)"),
) -> ActivityList:
    with http_errors():
        rows = await activity_app(bind_scope(db, org)).list(
            contact_id=contact_id, limit=limit, before=before
        )
    return ActivityList(items=[_out(activity) for activity in rows])


@router.post("/{contact_id}/notes", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def create_note(
    contact_id: uuid.UUID,
    body: NoteCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ActivityOut:
    with http_errors():
        activity = await activity_app(bind_scope(db, org)).create_note(
            contact_id=contact_id, body=body.body
        )
    return _out(activity)


class TaskCreate(BaseModel):
    title: str = Field(min_length=1)
    due: str | None = None


@router.post("/{contact_id}/tasks", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    contact_id: uuid.UUID,
    body: TaskCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ActivityOut:
    with http_errors():
        activity = await activity_app(bind_scope(db, org)).create_task(
            contact_id=contact_id, title=body.title, due=body.due
        )
    return _out(activity)


class BulkTagRequest(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    name: str = Field(min_length=1, max_length=120)
    action: str = Field(default="add", pattern="^(add|remove)$")


class BulkResult(BaseModel):
    requested: int
    affected: int
    skipped: int


@router.post("/bulk/tag", response_model=BulkResult)
async def bulk_tag_contacts(
    body: BulkTagRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> BulkResult:
    with http_errors():
        result = await activity_app(bind_scope(db, org)).bulk_tag(
            contact_ids=body.contact_ids, name=body.name, action=body.action
        )
    return BulkResult(requested=result.requested, affected=result.affected, skipped=result.skipped)


class BulkDraftRequest(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    body: str = Field(min_length=1, max_length=1600)


@router.post("/bulk/sms-draft", response_model=BulkResult)
async def bulk_draft_sms(
    body: BulkDraftRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> BulkResult:
    with http_errors():
        result = await activity_app(bind_scope(db, org)).bulk_sms_draft(
            contact_ids=body.contact_ids, body=body.body
        )
    return BulkResult(requested=result.requested, affected=result.affected, skipped=result.skipped)


class TaskOut(BaseModel):
    id: uuid.UUID
    title: str
    due: str | None = None
    done: bool = False
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    actor: str
    created_at: datetime


class TaskListOut(BaseModel):
    items: list[TaskOut]
    total: int


def _task_out(activity: Activity, contact_name: str | None) -> TaskOut:
    meta = activity.meta or {}
    return TaskOut(
        id=activity.id,
        title=activity.body,
        due=meta.get("due"),
        done=bool(meta.get("done")),
        contact_id=activity.contact_id,
        contact_name=contact_name,
        actor=activity.actor,
        created_at=activity.created_at,
    )


@router.get("/list/tasks", response_model=TaskListOut)
async def list_tasks(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    done: bool | None = Query(default=None, description="Filter by completion state"),
    bucket: str | None = Query(
        default=None,
        description="open/overdue/today/upcoming/no_date/completed/all; overrides done when set",
    ),
    contact_id: uuid.UUID | None = Query(default=None, description="Limit to one visible contact"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> TaskListOut:
    with http_errors():
        page = await activity_app(bind_scope(db, org)).list_tasks(
            done=done, limit=limit, offset=offset, bucket=bucket, contact_id=contact_id
        )
    return TaskListOut(
        items=[_task_out(activity, name) for activity, name in page.rows], total=page.total
    )


class TaskUpdate(BaseModel):
    done: bool | None = None
    title: str | None = None
    due: str | None = None


@router.patch("/tasks/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> TaskOut:
    with http_errors():
        activity, contact_name = await activity_app(bind_scope(db, org)).update_task(
            task_id=task_id,
            done=body.done,
            title=body.title,
            due=body.due,
            fields=body.model_fields_set,
        )
    return _task_out(activity, contact_name)


class DraftOut(BaseModel):
    id: uuid.UUID
    body: str
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    channel: str | None = None
    bulk_draft: bool = False
    created_at: datetime


class DraftListOut(BaseModel):
    items: list[DraftOut]
    total: int


def _draft_out(activity: Activity, contact_name: str | None) -> DraftOut:
    meta = activity.meta or {}
    return DraftOut(
        id=activity.id,
        body=activity.body,
        contact_id=activity.contact_id,
        contact_name=contact_name,
        channel=meta.get("channel"),
        bulk_draft=bool(meta.get("bulk_draft")),
        created_at=activity.created_at,
    )


@router.get("/list/drafts", response_model=DraftListOut)
async def list_drafts(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    contact_id: uuid.UUID | None = Query(default=None, description="Limit to one visible contact"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> DraftListOut:
    with http_errors():
        page = await activity_app(bind_scope(db, org)).list_drafts(
            contact_id=contact_id, limit=limit, offset=offset
        )
    return DraftListOut(
        items=[_draft_out(activity, name) for activity, name in page.rows], total=page.total
    )


class CompanyRow(BaseModel):
    name: str
    contact_count: int


class CompanyListOut(BaseModel):
    items: list[CompanyRow]
    total: int


@router.get("/list/companies", response_model=CompanyListOut)
async def list_companies(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    q: str | None = Query(default=None, description="Case-insensitive company filter"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> CompanyListOut:
    page = await activity_app(bind_scope(db, org)).list_companies(q=q, limit=limit, offset=offset)
    return CompanyListOut(
        items=[CompanyRow(name=item.name, contact_count=item.contact_count) for item in page.items],
        total=page.total,
    )


from src.core.permissions import enforce_module

enforce_module(router, "contacts")
