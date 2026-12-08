from __future__ import annotations
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import AbstractSet
from sqlalchemy import Integer, and_, case, cast, func, or_, select
from src.core.models.activity import Activity
from src.core.models.crm import Contact
from src.core.scope import Scope
from src.services._errors import InvalidInput, NotFound
from src.services.customer_relationships._tags import ensure_tag
from src.services.org_clock import local_today, timezone_from_settings
from src.services.timeline import record


@dataclass(frozen=True, slots=True)
class BulkOutcome:
    requested: int
    affected: int
    skipped: int


@dataclass(frozen=True, slots=True)
class TaskPage:
    rows: list[tuple[Activity, str | None]]
    total: int


@dataclass(frozen=True, slots=True)
class CompanyItem:
    name: str
    contact_count: int


@dataclass(frozen=True, slots=True)
class CompanyPage:
    items: list[CompanyItem]
    total: int


@dataclass(frozen=True, slots=True)
class DraftPage:
    rows: list[tuple[Activity, str | None]]
    total: int


TASK_BUCKETS = frozenset({"open", "overdue", "today", "upcoming", "no_date", "completed", "all"})
_DUE_YMD_RE = "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"


def parse_due_ymd(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise InvalidInput("due must be a calendar date YYYY-MM-DD")
    text = raw.strip()
    if not text:
        return None
    day = text[:10]
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise InvalidInput("due must be a calendar date YYYY-MM-DD") from exc
    if day != parsed.isoformat():
        raise InvalidInput("due must be a calendar date YYYY-MM-DD")
    return parsed.isoformat()


class ActivityWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _require_contact(self, contact_id: uuid.UUID) -> Contact:
        contact = (
            await self.db.execute(self.scope.select(Contact).where(Contact.id == contact_id))
        ).scalar_one_or_none()
        if contact is None:
            raise NotFound("Contact not found")
        return contact

    async def list(
        self, *, contact_id: uuid.UUID, limit: int, before: datetime | None
    ) -> list[Activity]:
        await self._require_contact(contact_id)
        statement = select(Activity).where(
            Activity.org_id == self.scope.organization_id, Activity.contact_id == contact_id
        )
        if before is not None:
            statement = statement.where(Activity.created_at < before)
        statement = statement.order_by(Activity.created_at.desc()).limit(limit)
        return list((await self.db.execute(statement)).scalars().all())

    async def create_note(self, *, contact_id: uuid.UUID, body: str) -> Activity:
        await self._require_contact(contact_id)
        return await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=contact_id,
            kind="note",
            body=body.strip(),
            actor=self.scope.actor,
        )

    async def create_task(self, *, contact_id: uuid.UUID, title: str, due: str | None) -> Activity:
        await self._require_contact(contact_id)
        cleaned = title.strip()
        if not cleaned:
            raise InvalidInput("title required")
        due_value = parse_due_ymd(due)
        return await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=contact_id,
            kind="task",
            body=cleaned,
            actor=self.scope.actor,
            meta={"due": due_value, "done": False},
        )

    async def _scoped_contacts(self, contact_ids: list[uuid.UUID]) -> list[Contact]:
        unique_ids = list(dict.fromkeys(contact_ids))
        statement = self.scope.select(Contact).where(Contact.id.in_(unique_ids))
        return list((await self.db.execute(statement)).scalars().all())

    async def bulk_tag(
        self, *, contact_ids: list[uuid.UUID], name: str, action: str
    ) -> BulkOutcome:
        tag_name = name.strip()
        if not tag_name:
            raise InvalidInput("tag name required")
        contacts = await self._scoped_contacts(contact_ids)
        if action == "add":
            await ensure_tag(self.scope, tag_name)
        affected = 0
        for contact in contacts:
            existing = contact.tags or []
            if action == "add" and tag_name not in existing:
                contact.tags = [*existing, tag_name]
                await record(
                    self.db,
                    org_id=self.scope.organization_id,
                    contact_id=contact.id,
                    kind="tag_added",
                    body=tag_name,
                    actor=self.scope.actor,
                    meta={"tag": tag_name, "bulk": True},
                )
                affected += 1
            elif action == "remove" and tag_name in existing:
                contact.tags = [tag for tag in existing if tag != tag_name]
                await record(
                    self.db,
                    org_id=self.scope.organization_id,
                    contact_id=contact.id,
                    kind="tag_removed",
                    body=tag_name,
                    actor=self.scope.actor,
                    meta={"tag": tag_name, "bulk": True},
                )
                affected += 1
        await self.db.flush()
        return BulkOutcome(
            requested=len(contact_ids), affected=affected, skipped=len(contact_ids) - affected
        )

    async def bulk_sms_draft(self, *, contact_ids: list[uuid.UUID], body: str) -> BulkOutcome:
        message = body.strip()
        if not message:
            raise InvalidInput("message body required")
        contacts = await self._scoped_contacts(contact_ids)
        affected = 0
        for contact in contacts:
            if contact.dnc:
                continue
            await record(
                self.db,
                org_id=self.scope.organization_id,
                contact_id=contact.id,
                kind="note",
                body=message,
                actor=self.scope.actor,
                meta={"bulk_draft": True, "channel": "sms", "draft": True},
            )
            affected += 1
        await self.db.flush()
        return BulkOutcome(
            requested=len(contact_ids), affected=affected, skipped=len(contact_ids) - affected
        )

    def _task_contact_join(self):
        return (
            select(Activity, Contact)
            .outerjoin(
                Contact,
                (Contact.id == Activity.contact_id)
                & (Contact.org_id == self.scope.organization_id),
            )
            .where(Activity.org_id == self.scope.organization_id)
        )

    def _assigned_task_wall(self, statement):
        viewer = self.scope.viewer
        if viewer.restricts_assigned_data:
            statement = statement.where(
                or_(Activity.contact_id.is_(None), Contact.assigned_to == viewer.assignment_user_id)
            )
        return statement

    def _org_today(self) -> str:
        return local_today(
            timezone_from_settings(getattr(self.scope.organization, "settings", None))
        )

    def _valid_due_day(self, due_text):
        ymd = func.substr(due_text, 1, 10)
        looks = ymd.op("~")(_DUE_YMD_RE)
        year = case((looks, cast(func.substr(ymd, 1, 4), Integer)), else_=None)
        month = case((looks, cast(func.substr(ymd, 6, 2), Integer)), else_=None)
        day = case((looks, cast(func.substr(ymd, 9, 2), Integer)), else_=None)
        leap = and_(year % 4 == 0, or_(year % 100 != 0, year % 400 == 0))
        dim = case(
            (month == 2, case((leap, 29), else_=28)), (month.in_((4, 6, 9, 11)), 30), else_=31
        )
        valid_due = and_(looks, year >= 1, year <= 9999, day >= 1, day <= dim)
        safe = case((valid_due, ymd), else_=None)
        return (valid_due, ymd, safe)

    def _apply_task_bucket(self, statement, *, done: bool | None, bucket: str | None):
        done_true = Activity.meta["done"].astext == "true"
        open_clause = func.coalesce(Activity.meta["done"].astext, "false") != "true"
        due_text = Activity.meta["due"].astext
        valid_due, due_day, safe_day = self._valid_due_day(due_text)
        today = self._org_today()
        if bucket:
            if bucket not in TASK_BUCKETS:
                raise InvalidInput(f"unknown task filter {bucket!r}")
            if bucket == "completed":
                return statement.where(done_true)
            if bucket == "all":
                return statement
            statement = statement.where(open_clause)
            if bucket == "open":
                return statement
            if bucket == "overdue":
                return statement.where(valid_due, due_day < today)
            if bucket == "today":
                return statement.where(valid_due, due_day == today)
            if bucket == "upcoming":
                return statement.where(valid_due, due_day > today)
            if bucket == "no_date":
                return statement.where(
                    or_(due_text.is_(None), due_text == "", safe_day.is_(None), safe_day != due_day)
                )
            return statement
        if done is not None:
            if done:
                return statement.where(done_true)
            return statement.where(open_clause)
        return statement

    async def list_tasks(
        self,
        *,
        done: bool | None,
        limit: int,
        offset: int,
        bucket: str | None = None,
        contact_id: uuid.UUID | None = None,
    ) -> TaskPage:
        statement = self._task_contact_join().where(Activity.kind == "task")
        statement = self._assigned_task_wall(statement)
        if contact_id is not None:
            await self._require_contact(contact_id)
            statement = statement.where(Activity.contact_id == contact_id)
        statement = self._apply_task_bucket(statement, done=done, bucket=bucket)
        total = int(
            (
                await self.db.execute(select(func.count()).select_from(statement.subquery()))
            ).scalar_one()
        )
        rows = (
            await self.db.execute(
                statement.order_by(Activity.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
        return TaskPage(
            rows=[(activity, contact.full_name if contact else None) for activity, contact in rows],
            total=total,
        )

    async def update_task(
        self,
        *,
        task_id: uuid.UUID,
        done: bool | None = None,
        title: str | None = None,
        due: str | None = None,
        fields: AbstractSet[str] | None = None,
    ) -> tuple[Activity, str | None]:
        changed = fields if fields is not None else {"done"}
        if not changed:
            raise InvalidInput("no task fields to update")
        activity = (
            await self.db.execute(
                select(Activity).where(
                    Activity.id == task_id,
                    Activity.org_id == self.scope.organization_id,
                    Activity.kind == "task",
                )
            )
        ).scalar_one_or_none()
        if activity is None:
            raise NotFound("Task not found")
        contact = None
        if activity.contact_id is not None:
            try:
                contact = await self._require_contact(activity.contact_id)
            except NotFound as exc:
                raise NotFound("Task not found") from exc
        meta = dict(activity.meta or {})
        if "title" in changed:
            cleaned = (title or "").strip()
            if not cleaned:
                raise InvalidInput("title required")
            activity.body = cleaned
        if "due" in changed:
            meta["due"] = parse_due_ymd(due)
        if "done" in changed:
            if done is None:
                raise InvalidInput("done cannot be null")
            meta["done"] = bool(done)
        activity.meta = meta
        await self.db.flush()
        return (activity, contact.full_name if contact else None)

    async def list_drafts(
        self, *, contact_id: uuid.UUID | None, limit: int, offset: int
    ) -> DraftPage:
        channel = func.lower(func.coalesce(Activity.meta["channel"].astext, ""))
        statement = self._task_contact_join().where(
            Activity.kind == "note",
            or_(
                and_(
                    Activity.meta["bulk_draft"].astext == "true",
                    or_(channel == "sms", channel == ""),
                ),
                and_(Activity.meta["draft"].astext == "true", channel == "sms"),
            ),
        )
        statement = self._assigned_task_wall(statement)
        if contact_id is not None:
            await self._require_contact(contact_id)
            statement = statement.where(Activity.contact_id == contact_id)
        total = int(
            (
                await self.db.execute(select(func.count()).select_from(statement.subquery()))
            ).scalar_one()
        )
        rows = (
            await self.db.execute(
                statement.order_by(Activity.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
        return DraftPage(
            rows=[(activity, contact.full_name if contact else None) for activity, contact in rows],
            total=total,
        )

    async def list_companies(self, *, q: str | None, limit: int, offset: int) -> CompanyPage:
        statement = self.scope.select(Contact).where(
            Contact.company.isnot(None), func.trim(Contact.company) != ""
        )
        if q:
            statement = statement.where(Contact.company.ilike(f"%{q}%"))
        subquery = statement.subquery()
        grouped = select(subquery.c.company, func.count().label("n")).group_by(subquery.c.company)
        total = int(
            (
                await self.db.execute(select(func.count()).select_from(grouped.subquery()))
            ).scalar_one()
        )
        rows = (
            await self.db.execute(
                grouped.order_by(func.count().desc(), subquery.c.company)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        return CompanyPage(
            items=[CompanyItem(name=name, contact_count=int(count)) for name, count in rows],
            total=total,
        )
