from __future__ import annotations
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Awaitable, Callable
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from src.core.models.organization import OrgMember
from src.core.models.pm import (
    PM_FEEDBACK_KINDS,
    PM_TASK_PRIORITIES,
    PM_TASK_STATES,
    PmFeedback,
    PmLabel,
    PmTask,
    PmTaskLabel,
    PmTaskTriage,
)
from src.core.principals import stamp_owned_audit
from src.core.scope import Scope
from src.services import pm as pm_svc
from src.services import timeline
from src.services._errors import Conflict, InvalidInput, NotFound, ServiceUnavailable

TaskLoader = Callable[..., Awaitable[PmTask]]
FEEDBACK_BODY_MAX = 2000


async def get_task_entity(
    db: AsyncSession, org_id: uuid.UUID, task_id: uuid.UUID, *, for_update: bool = False
) -> PmTask:
    statement = (
        select(PmTask)
        .where(PmTask.id == task_id, PmTask.org_id == org_id)
        .options(selectinload(PmTask.labels))
    )
    if for_update:
        statement = statement.with_for_update()
    task = (await db.execute(statement)).scalar_one_or_none()
    if task is None:
        raise NotFound("Task not found")
    return task


def require_visible_task(
    task: PmTask, *, restricts_assigned_data: bool, actor_id: uuid.UUID
) -> None:
    if restricts_assigned_data and task.assignee_id != actor_id:
        raise NotFound("Task not found")


def _parse_state_filter(state: str | None) -> str | None:
    if not state:
        return None
    if state not in PM_TASK_STATES:
        raise InvalidInput("invalid task state")
    return state


class PmTicketTasks:
    def __init__(
        self,
        db: AsyncSession,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        actor: str,
        impersonating: bool,
        envelope: Any | None = None,
        restricts_assigned_data: bool = False,
        actor_id: uuid.UUID | None = None,
    ) -> None:
        self.db = db
        self.org_id = org_id
        self.user_id = user_id
        self.actor = actor
        self.impersonating = impersonating
        self.envelope = envelope
        self.restricts_assigned_data = restricts_assigned_data
        self.actor_id = actor_id

    async def _require_assignable_member(self, assignee_id: uuid.UUID | None) -> None:
        if assignee_id is None:
            return
        member = (
            await self.db.execute(
                select(OrgMember.user_id).where(
                    OrgMember.org_id == self.org_id, OrgMember.user_id == assignee_id
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise InvalidInput("assignee_id must be a member of this organization")

    async def board(
        self,
    ) -> dict[str, Any]:
        board = await pm_svc.ensure_default_board(self.db, self.org_id)
        if self.restricts_assigned_data:
            predicates = (PmTask.assignee_id == self.actor_id,)
        else:
            predicates = ()
        tasks = await pm_svc.load_board_tasks(
            self.db, self.org_id, board.id, extra_predicates=predicates
        )
        label_ids = await pm_svc.load_label_ids(self.db, self.org_id, [task.id for task in tasks])
        payload = pm_svc.build_kanban(board, tasks, label_ids)
        return pm_svc.apply_board_byte_budget(payload)

    async def list_tasks(
        self,
        *,
        state: str | None,
        assignee: uuid.UUID | None,
        label: uuid.UUID | None,
        priority: str | None,
        q: str | None,
        limit: int,
    ) -> dict[str, Any]:
        board = await pm_svc.ensure_default_board(self.db, self.org_id)
        predicates = [PmTask.org_id == self.org_id, PmTask.board_id == board.id]
        parsed_state = _parse_state_filter(state)
        if parsed_state:
            predicates.append(PmTask.state == parsed_state)
        if assignee is not None:
            predicates.append(PmTask.assignee_id == assignee)
        if priority:
            predicates.append(PmTask.priority == pm_svc.normalize_priority(priority))
        if q:
            like = f"%{q.strip()}%"
            predicates.append(
                PmTask.title.ilike(like)
                | PmTask.identifier.ilike(like)
                | PmTask.description.ilike(like)
            )
        if label is not None:
            predicates.append(
                PmTask.id.in_(
                    select(PmTaskLabel.task_id).where(
                        PmTaskLabel.org_id == self.org_id, PmTaskLabel.label_id == label
                    )
                )
            )
        if self.restricts_assigned_data:
            predicates.append(PmTask.assignee_id == self.actor_id)
        order_by = (PmTask.state, PmTask.position, PmTask.seq)
        rows = (
            await self.db.execute(
                pm_svc.projected_task_query(*predicates, order_by=order_by, limit=limit)
            )
        ).all()
        label_ids = await pm_svc.load_label_ids(self.db, self.org_id, [row.id for row in rows])
        payload = [
            pm_svc.serialize_projected_task(row, label_ids=label_ids.get(str(row.id), []))
            for row in rows
        ]
        bounded, truncation = pm_svc.apply_byte_budget(payload)
        return {"tasks": bounded, "truncation": truncation}

    async def get_task(
        self,
        task_id: uuid.UUID,
        *,
        task_loader: TaskLoader,
    ) -> dict[str, Any]:
        task = await task_loader(self.db, self.org_id, task_id)
        require_visible_task(
            task, restricts_assigned_data=self.restricts_assigned_data, actor_id=self.actor_id
        )
        payload = pm_svc.serialize_task(task, include_description=True)
        return payload

    async def create_task(
        self,
        body: Any,
        *,
        enforce_description: Callable[..., None],
    ) -> dict[str, Any]:
        title = (body.title or "").strip()
        if not title:
            raise InvalidInput("title is required")
        enforce_description(body.description)
        if body.state not in PM_TASK_STATES:
            raise InvalidInput("invalid task state")
        if body.priority not in PM_TASK_PRIORITIES:
            raise InvalidInput("invalid task priority")
        if body.kind != "ticket" or body.parent_id is not None:
            raise ServiceUnavailable("Tasks hierarchy is not available")
        await self._require_assignable_member(body.assignee_id)
        board = await pm_svc.ensure_default_board(self.db, self.org_id)
        task = await pm_svc.create_task(
            self.db,
            org_id=self.org_id,
            board=board,
            title=title,
            description=body.description,
            state=body.state,
            priority=body.priority,
            assignee_id=body.assignee_id,
            start_date=body.start_date,
            due_date=body.due_date,
            actor=self.actor,
        )
        carrier = self.envelope or SimpleNamespace(
            org=SimpleNamespace(id=self.org_id),
            user=SimpleNamespace(user_id=self.user_id),
            audit_actor_id=self.user_id,
            impersonating=self.impersonating,
        )
        await stamp_owned_audit(
            self.db,
            carrier,
            action="pm_task_created",
            target_type="pm_task",
            target_id=str(task.id),
        )
        if body.label_ids:
            await pm_svc.set_task_labels(self.db, self.org_id, task, body.label_ids)
            await self.db.refresh(task)
        if task.assignee_id is not None and task.assignee_id != self.user_id:
            await timeline.record(
                self.db,
                org_id=self.org_id,
                contact_id=None,
                kind="task_assigned",
                actor=self.actor,
                meta={
                    "target_user_id": str(task.assignee_id),
                    "task_id": str(task.id),
                    "task_identifier": task.identifier,
                },
            )
        return pm_svc.serialize_task(task, include_description=True)

    async def update_task(
        self,
        task_id: uuid.UUID,
        body: Any,
        *,
        revision: str | None,
        task_loader: TaskLoader,
        enforce_description: Callable[..., None],
    ) -> dict[str, Any]:
        task = await task_loader(self.db, self.org_id, task_id, for_update=True)
        require_visible_task(
            task, restricts_assigned_data=self.restricts_assigned_data, actor_id=self.actor_id
        )
        current_revision = task.updated_at.isoformat() if task.updated_at else None
        if not revision or revision != current_revision:
            raise Conflict(
                {
                    "reason": "ticket_revision_conflict",
                    "message": "CRM task changed after it was opened",
                }
            )
        await self._require_assignable_member(body.assignee_id)
        enforce_description(body.description, stored=task.description)
        prior_assignee_id = task.assignee_id
        if body.state is not None and body.state not in PM_TASK_STATES:
            raise InvalidInput("invalid task state")
        if body.title is not None:
            title = body.title.strip()
            if not title:
                raise InvalidInput("title cannot be blank")
            task.title = title
        if body.description is not None:
            task.description = body.description
        if body.state is not None:
            task.state = body.state
            if body.state in ("done", "cancelled") and task.completed_at is None:
                task.completed_at = datetime.now(timezone.utc)
            elif body.state not in ("done", "cancelled"):
                task.completed_at = None
        if body.priority is not None:
            if body.priority not in PM_TASK_PRIORITIES:
                raise InvalidInput("invalid task priority")
            task.priority = body.priority
        if body.assignee_id is not None:
            task.assignee_id = body.assignee_id
        if body.start_date is not None:
            task.start_date = body.start_date
        if body.due_date is not None:
            task.due_date = body.due_date
        if body.position is not None:
            task.position = body.position
        task.updated_by = self.actor
        if body.label_ids is not None:
            await pm_svc.set_task_labels(self.db, self.org_id, task, body.label_ids)
        await self.db.flush()
        await self.db.refresh(task)
        if (
            task.assignee_id is not None
            and task.assignee_id != prior_assignee_id
            and (task.assignee_id != self.user_id)
        ):
            await timeline.record(
                self.db,
                org_id=self.org_id,
                contact_id=None,
                kind="task_assigned",
                actor=self.actor,
                meta={
                    "target_user_id": str(task.assignee_id),
                    "task_id": str(task.id),
                    "task_identifier": task.identifier,
                },
            )
        return pm_svc.serialize_task(task, include_description=True)

    async def list_labels(self) -> dict[str, Any]:
        rows = (
            (
                await self.db.execute(
                    select(PmLabel).where(PmLabel.org_id == self.org_id).order_by(PmLabel.name)
                )
            )
            .scalars()
            .all()
        )
        return {"labels": [pm_svc.serialize_label(label) for label in rows]}


class PmWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db
        self.actor = f"user:{scope.user_id}"
        self.restricts_assigned_data = scope.viewer.restricts_assigned_data
        self.actor_id = scope.viewer.assignment_user_id

    async def delete_task(self, task_id: uuid.UUID, *, task_loader: TaskLoader) -> dict[str, Any]:
        task = await task_loader(self.db, self.scope.organization_id, task_id)
        require_visible_task(
            task, restricts_assigned_data=self.restricts_assigned_data, actor_id=self.actor_id
        )
        await audit_pm_delete(self.scope, task)
        await self.db.delete(task)
        await self.db.flush()
        return {"deleted": True, "id": str(task_id)}

    async def create_triage(
        self,
        task_id: uuid.UUID,
        *,
        outcome: str,
        reason: str,
        idempotency_key: str,
        task_loader: TaskLoader = get_task_entity,
    ) -> dict[str, Any]:
        clean_outcome = (outcome or "").strip().lower()
        if clean_outcome not in pm_svc.TRIAGE_OUTCOMES:
            raise InvalidInput("invalid triage outcome")
        reason_text = (reason or "").strip()
        if not reason_text:
            raise InvalidInput("reason is required")
        key = (idempotency_key or "").strip()
        if not key:
            raise InvalidInput("idempotency_key is required")
        task = await task_loader(self.db, self.scope.organization_id, task_id)
        org_id = self.scope.organization_id
        await self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"pm_task_triage:{org_id}:{task.id}"},
        )
        existing = (
            await self.db.execute(
                select(PmTaskTriage).where(
                    PmTaskTriage.org_id == org_id,
                    PmTaskTriage.task_id == task.id,
                    PmTaskTriage.idempotency_key == key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            record = serialize_triage_record(existing)
            record["idempotent"] = True
            return record
        row = PmTaskTriage(
            org_id=org_id,
            task_id=task.id,
            outcome=clean_outcome,
            reason=reason_text,
            actor_user_id=self.scope.user_id,
            actor=self.actor,
            idempotency_key=key,
        )
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        from src.core.permissions import audit

        await audit(
            self.db,
            org_id=org_id,
            actor_user_id=self.scope.user_id,
            action="pm_task_triaged",
            impersonated=self.scope.impersonating,
            target_type="pm_task",
            target_id=str(task_id),
            meta={"triage_id": str(row.id), "outcome": clean_outcome},
        )
        record = serialize_triage_record(row)
        record["idempotent"] = False
        return record

    async def list_triage(
        self, task_id: uuid.UUID, *, task_loader: TaskLoader = get_task_entity
    ) -> dict[str, Any]:
        task = await task_loader(self.db, self.scope.organization_id, task_id)
        rows = (
            (
                await self.db.execute(
                    select(PmTaskTriage)
                    .where(
                        PmTaskTriage.org_id == self.scope.organization_id,
                        PmTaskTriage.task_id == task.id,
                    )
                    .order_by(PmTaskTriage.created_at, PmTaskTriage.id)
                )
            )
            .scalars()
            .all()
        )
        return {"triage": [serialize_triage_record(row) for row in rows]}

    async def create_feedback(
        self,
        *,
        kind: str,
        body: str,
        task_id: uuid.UUID | None = None,
        task_loader: TaskLoader = get_task_entity,
    ) -> dict[str, Any]:
        clean_kind = (kind or "").strip().lower()
        if clean_kind not in PM_FEEDBACK_KINDS:
            raise InvalidInput("invalid feedback kind")
        body_text = (body or "").strip()
        if not body_text or len(body_text) > FEEDBACK_BODY_MAX:
            raise InvalidInput("invalid feedback body")
        task: PmTask | None = None
        if task_id is not None:
            task = await task_loader(self.db, self.scope.organization_id, task_id)
        org_id = self.scope.organization_id
        row = PmFeedback(
            org_id=org_id,
            task_id=task.id if task is not None else None,
            task_ref=task.identifier if task is not None else None,
            kind=clean_kind,
            body=body_text,
            actor_user_id=self.scope.user_id,
            actor=self.actor,
        )
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        from src.core.permissions import audit

        await audit(
            self.db,
            org_id=org_id,
            actor_user_id=self.scope.user_id,
            action="pm_feedback_filed",
            impersonated=self.scope.impersonating,
            target_type="pm_feedback",
            target_id=str(row.id),
            meta={"task_id": str(task.id) if task is not None else None, "kind": clean_kind},
        )
        return serialize_feedback_record(row)

    async def list_feedback(
        self, *, task_id: uuid.UUID | None = None, task_loader: TaskLoader = get_task_entity
    ) -> dict[str, Any]:
        org_id = self.scope.organization_id
        if task_id is not None:
            await task_loader(self.db, org_id, task_id)
        statement = select(PmFeedback).where(PmFeedback.org_id == org_id)
        if task_id is not None:
            statement = statement.where(PmFeedback.task_id == task_id)
        rows = (
            (await self.db.execute(statement.order_by(PmFeedback.created_at, PmFeedback.id)))
            .scalars()
            .all()
        )
        return {"feedback": [serialize_feedback_record(row) for row in rows]}

    async def get_feedback(self, feedback_id: uuid.UUID) -> dict[str, Any]:
        row = (
            await self.db.execute(
                select(PmFeedback).where(
                    PmFeedback.id == feedback_id, PmFeedback.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound("Feedback not found")
        return serialize_feedback_record(row)

    async def create_label(self, *, name: str, color: str) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise InvalidInput("name is required")
        existing = (
            await self.db.execute(
                select(PmLabel).where(
                    PmLabel.org_id == self.scope.organization_id, PmLabel.name == clean_name
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise Conflict("A label with that name already exists")
        label = PmLabel(org_id=self.scope.organization_id, name=clean_name, color=color)
        self.db.add(label)
        await self.db.flush()
        await self.db.refresh(label)
        return pm_svc.serialize_label(label)

    async def delete_label(self, label_id: uuid.UUID) -> dict[str, Any]:
        label = (
            await self.db.execute(
                select(PmLabel).where(
                    PmLabel.id == label_id, PmLabel.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if label is None:
            raise NotFound("label not found")
        await self.db.delete(label)
        await self.db.flush()
        await audit_label_delete(self.scope, label_id)
        return {"deleted": True, "id": str(label_id)}


async def audit_label_delete(scope: Scope, label_id: uuid.UUID) -> None:
    from src.core.permissions import audit

    await audit(
        scope.db,
        org_id=scope.organization_id,
        actor_user_id=scope.user_id,
        action="pm_label_deleted",
        impersonated=scope.impersonating,
        target_type="pm_label",
        target_id=str(label_id),
    )


async def audit_pm_delete(scope: Scope, task: PmTask) -> None:
    from src.core.permissions import audit

    await audit(
        scope.db,
        org_id=scope.organization_id,
        actor_user_id=scope.user_id,
        action="pm_task_deleted",
        impersonated=scope.impersonating,
        target_type="pm_task",
        target_id=str(task.id),
        meta={"identifier": task.identifier, "state": task.state},
    )


def serialize_triage_record(row: PmTaskTriage) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "task_id": str(row.task_id),
        "outcome": row.outcome,
        "reason": row.reason,
        "actor": row.actor,
        "actor_user_id": str(row.actor_user_id),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def serialize_feedback_record(row: PmFeedback) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "task_id": str(row.task_id) if row.task_id is not None else None,
        "task_ref": row.task_ref,
        "kind": row.kind,
        "body": row.body,
        "actor": row.actor,
        "actor_user_id": str(row.actor_user_id),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
