from __future__ import annotations
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified
from src.core.models.crm import Contact
from src.core.models.lean_fsm import JOB_STATUSES, JOB_VISIT_STATUSES, Job, JobVisit
from src.core.permissions import audit
from src.core.scope import Scope
from src.integrations import storage
from src.services._errors import BadGateway, BadRequest, InvalidInput, NotFound, UnsupportedMedia
from src.services.image_ops import exif_autoorient_bytes
from src.services.jobs import dispatch_by_member, materialize_visits, optimize_dispatch
from src.services.sales_delivery._lookups import require_contact

UTC = timezone.utc


@dataclass(frozen=True, slots=True)
class FieldVisit:
    visit: JobVisit
    job: Job
    contact_name: str | None


@dataclass(frozen=True, slots=True)
class MyDay:
    day: date
    member_user_id: uuid.UUID
    visits: list[FieldVisit]


def parse_day(date_str: str | None) -> date:
    if not date_str:
        return datetime.now(UTC).date()
    try:
        return date.fromisoformat(date_str)
    except ValueError:
        raise InvalidInput("date must be YYYY-MM-DD") from None


class JobWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def dispatch(self, date_str: str | None = None) -> dict[str, Any]:
        return await dispatch_by_member(
            self.db, org_id=self.scope.organization_id, day=parse_day(date_str)
        )

    async def optimize(self, date_str: str | None = None) -> dict[str, Any]:
        return await optimize_dispatch(
            self.db, org_id=self.scope.organization_id, day=parse_day(date_str)
        )

    async def list(
        self, *, status: str | None = None, contact_id: uuid.UUID | None = None
    ) -> list[Job]:
        statement = self.scope.select(Job)
        if status:
            statement = statement.where(Job.status == status)
        if contact_id is not None:
            statement = statement.where(Job.contact_id == contact_id)
        return list(
            (await self.db.execute(statement.order_by(Job.created_at.desc()))).scalars().all()
        )

    async def get(self, job_id: uuid.UUID) -> Job:
        job = (
            await self.db.execute(self.scope.select(Job).where(Job.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            raise NotFound("job not found")
        return job

    async def create(self, data: dict[str, Any]) -> Job:
        await require_contact(self.scope, data["contact_id"])
        if data.get("quote_id") is not None:
            from src.services.sales_delivery._quotes import QuoteWorkflows

            job = await QuoteWorkflows(self.scope).convert(data["quote_id"], data)
            await self.db.flush()
            return job
        job = Job(
            org_id=self.scope.organization_id,
            contact_id=data["contact_id"],
            quote_id=data.get("quote_id"),
            title=data["title"],
            status="scheduled",
            address=data.get("address"),
            notes=data.get("notes"),
            recurrence=data.get("recurrence"),
        )
        self.db.add(job)
        await self.db.flush()
        return job

    async def update(self, job_id: uuid.UUID, data: dict[str, Any]) -> Job:
        job = await self.get(job_id)
        if "status" in data and data["status"] not in JOB_STATUSES:
            raise InvalidInput("invalid status")
        for key, value in data.items():
            setattr(job, key, value)
        await self.db.flush()
        return job

    async def delete(self, job_id: uuid.UUID) -> None:
        job = await self.get(job_id)
        await self.db.delete(job)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="job_deleted",
            impersonated=self.scope.impersonating,
            target_type="job",
            target_id=str(job_id),
        )

    async def list_visits(self, job_id: uuid.UUID) -> list[JobVisit]:
        await self.get(job_id)
        return list(
            (
                await self.db.execute(
                    self.scope.select(JobVisit)
                    .where(JobVisit.job_id == job_id)
                    .order_by(JobVisit.start_utc)
                )
            )
            .scalars()
            .all()
        )

    async def schedule_visits(
        self,
        job_id: uuid.UUID,
        *,
        start: datetime,
        duration_min: int,
        member_id: uuid.UUID | None,
        timezone_name: str,
        horizon_days: int,
    ) -> dict[str, Any]:
        job = await self.get(job_id)
        return await materialize_visits(
            self.db,
            job=job,
            start=start,
            duration_min=duration_min,
            member_id=member_id,
            timezone_name=timezone_name,
            horizon_days=horizon_days,
        )

    async def get_visit(self, job_id: uuid.UUID, visit_id: uuid.UUID) -> JobVisit:
        visit = (
            await self.db.execute(
                self.scope.select(JobVisit).where(
                    JobVisit.job_id == job_id, JobVisit.id == visit_id
                )
            )
        ).scalar_one_or_none()
        if visit is None:
            raise NotFound("visit not found")
        return visit

    async def update_visit(
        self, job_id: uuid.UUID, visit_id: uuid.UUID, data: dict[str, Any]
    ) -> JobVisit:
        visit = await self.get_visit(job_id, visit_id)
        if "status" in data:
            new_status = data["status"]
            if new_status not in JOB_VISIT_STATUSES:
                raise InvalidInput("invalid visit status")
            if new_status == "done" and visit.status != "done":
                visit.completed_at = datetime.now(UTC)
                visit.completed_by = self.scope.actor
            elif new_status != "done" and visit.status == "done":
                visit.completed_at = None
                visit.completed_by = None
            visit.status = new_status
        if "checklist" in data:
            visit.checklist = list(data["checklist"] or [])
            flag_modified(visit, "checklist")
        if "notes" in data:
            visit.notes = data["notes"]
        if "assigned_member_user_id" in data:
            visit.assigned_member_user_id = data["assigned_member_user_id"]
        await self.db.flush()
        await self.db.refresh(visit)
        return visit

    async def add_photo(
        self,
        job_id: uuid.UUID,
        visit_id: uuid.UUID,
        *,
        raw: bytes,
        content_type: str,
        filename: str | None,
        caption: str | None,
        slot: str,
    ) -> JobVisit:
        visit = await self.get_visit(job_id, visit_id)
        mime = (content_type or "").split(";")[0].strip().lower()
        if mime not in storage.ALLOWED_MMS_MIME or not mime.startswith("image/"):
            raise UnsupportedMedia("unsupported image type")
        if not raw:
            raise BadRequest("empty file")
        data = exif_autoorient_bytes(raw, mime)
        result = await storage.upload_mms_media(
            org_id=str(self.scope.organization_id), data=data, content_type=mime, filename=filename
        )
        if not result.get("ok"):
            raise BadGateway(result.get("error") or "photo upload failed")
        slot_norm = slot if slot in ("before", "after", "other") else "other"
        photo = {
            "url": result["url"],
            "path": result.get("path"),
            "caption": (caption or "").strip() or None,
            "slot": slot_norm,
            "taken_at": datetime.now(UTC).isoformat(),
            "by": self.scope.actor,
        }
        visit.photos = list(visit.photos or []) + [photo]
        flag_modified(visit, "photos")
        await self.db.flush()
        await self.db.refresh(visit)
        return visit

    async def my_day(
        self, date_str: str | None = None, member_id: uuid.UUID | None = None
    ) -> MyDay:
        day = parse_day(date_str)
        who = member_id or self.scope.user_id
        day_start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
        day_end = day_start + timedelta(days=1)
        rows = (
            await self.db.execute(
                select(JobVisit, Job)
                .join(Job, Job.id == JobVisit.job_id)
                .where(
                    JobVisit.org_id == self.scope.organization_id,
                    JobVisit.assigned_member_user_id == who,
                    JobVisit.start_utc >= day_start,
                    JobVisit.start_utc < day_end,
                )
                .order_by(JobVisit.start_utc)
            )
        ).all()
        contact_ids = {job.contact_id for _visit, job in rows}
        names: dict[uuid.UUID, str] = {}
        if contact_ids:
            for contact in (
                (
                    await self.db.execute(
                        select(Contact).where(
                            Contact.org_id == self.scope.organization_id,
                            Contact.id.in_(contact_ids),
                        )
                    )
                )
                .scalars()
                .all()
            ):
                label = (
                    (contact.full_name or "").strip()
                    or contact.company
                    or contact.phone
                    or contact.email
                    or None
                )
                if label:
                    names[contact.id] = label
        return MyDay(
            day=day,
            member_user_id=who,
            visits=[
                FieldVisit(visit=visit, job=job, contact_name=names.get(job.contact_id))
                for visit, job in rows
            ],
        )
