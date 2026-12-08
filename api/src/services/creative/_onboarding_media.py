from __future__ import annotations
import logging
import re
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from src.core.config import settings
from src.core.models.onboarding import FunnelJob, OnboardingIntake
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.scope import Scope
from src.services import intake_form_defs as form_defs
from src.services._errors import Forbidden, InvalidInput
from src.services.creative._media_secrets import omit_domain_password
from src.services.creative._onboarding_sanitize import omit_named_key
from src.services.onboarding_settings import (
    apply_onboarding_patch,
    merged_onboarding_settings,
    validate_onboarding_patch,
)

logger = logging.getLogger(__name__)
ONBOARDING_REMINDER_KEY = "onboarding:reminder"
_ACTIVE_JOB_STATUSES = ("pending", "building", "deploying", "verifying")


def slugify(name: str) -> str:
    slug = re.sub("[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug or "client"


def def_payload(row, *, operator: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "version": row.version,
        "questions": form_defs.normalize_questions_for_serving(row.questions or []),
        "source": "db",
    }
    if operator:
        out["created_by"] = row.created_by
        out["created_at"] = row.created_at.isoformat() if row.created_at else None
    return out


class OnboardingWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _require_admin(self) -> None:
        if self.scope.viewer.role not in ADMIN_MEMBER_ROLES:
            raise Forbidden("owner or admin required")

    async def _get_row(self) -> OnboardingIntake | None:
        res = await self.db.execute(
            select(OnboardingIntake).where(OnboardingIntake.org_id == self.scope.organization_id)
        )
        return res.scalar_one_or_none()

    async def _stamp_meta(self, data: dict, *, is_client: bool) -> dict:
        data = dict(data or {})
        meta = dict(data.get("_meta") or {}) if isinstance(data.get("_meta"), dict) else {}
        meta["last_writer"] = {
            "user_id": str(self.scope.user_id),
            "is_client": bool(is_client),
            "at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            meta["form_version"] = await form_defs.active_form_version(
                self.db, self.scope.organization_id, self.scope.organization.parent_org_id
            )
        except Exception:
            meta["form_version"] = 0
        data["_meta"] = meta
        return data

    async def _upsert(self, data: dict, *, submit: bool) -> OnboardingIntake:
        row = await self._get_row()
        if row is None:
            row = OnboardingIntake(org_id=self.scope.organization_id, data=data)
            self.db.add(row)
        else:
            row.data = data
        if submit:
            row.submitted = True
            row.submitted_at = datetime.now(timezone.utc)
        await self.db.flush()
        await self.db.refresh(row)
        return row

    async def get_media(self) -> dict[str, Any]:
        row = await self._get_row()
        if row is None:
            return {"data": {}, "submitted": False, "updated_at": None}
        return {
            "data": omit_domain_password(row.data or {}),
            "submitted": row.submitted,
            "updated_at": row.updated_at,
        }

    async def put_media(self, data: dict, *, is_client: bool) -> dict[str, Any]:
        cleaned = omit_domain_password(data)
        stamped = await self._stamp_meta(cleaned, is_client=is_client)
        row = await self._upsert(stamped, submit=False)
        return {"data": row.data or {}, "submitted": row.submitted, "updated_at": row.updated_at}

    async def _enqueue_funnel_job(self, data: dict) -> FunnelJob:
        existing = (
            (
                await self.db.execute(
                    select(FunnelJob)
                    .where(
                        FunnelJob.org_id == self.scope.organization_id,
                        FunnelJob.status.in_(_ACTIVE_JOB_STATUSES),
                    )
                    .order_by(FunnelJob.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        biz = str(data.get("businessName") or data.get("legalBusinessName") or "")
        job = existing or FunnelJob(org_id=self.scope.organization_id, source_type="onboarding")
        job.config = data
        job.business_name = biz or None
        job.slug = slugify(biz)
        services = data.get("services")
        job.niche = services[0] if isinstance(services, list) and services else None
        if existing is None:
            job.status = "pending"
            self.db.add(job)
        await self.db.flush()
        await self.db.refresh(job)
        return job

    async def submit_media(self, data: dict, *, is_client: bool) -> dict[str, Any]:
        clean = omit_named_key(data if isinstance(data, dict) else {})
        stamped = await self._stamp_meta(clean, is_client=is_client)
        row = await self._upsert(stamped, submit=True)
        if settings.onboarding_funnel_build_enabled:
            await self._enqueue_funnel_job(clean)
        try:
            from src.services.automation_actions import cancel_scheduled_by_key

            await cancel_scheduled_by_key(
                self.db, org_id=self.scope.organization_id, dedupe_key=ONBOARDING_REMINDER_KEY
            )
        except Exception:
            logger.warning("onboarding.reminder_cancel_failed org=%s", self.scope.organization_id)
        try:
            from src.services.automations import emit_event

            await emit_event(
                self.db,
                org_id=self.scope.organization_id,
                event="onboarding_submitted",
                data={"org_id": str(self.scope.organization_id)},
            )
        except Exception:
            logger.warning("onboarding.submitted_emit_failed org=%s", self.scope.organization_id)
        return {"data": row.data or {}, "submitted": row.submitted, "updated_at": row.updated_at}

    async def latest_job(self) -> dict[str, Any] | None:
        job = (
            (
                await self.db.execute(
                    select(FunnelJob)
                    .where(FunnelJob.org_id == self.scope.organization_id)
                    .order_by(FunnelJob.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        if job is None:
            return None
        return {
            "id": str(job.id),
            "status": job.status,
            "demo_url": job.demo_url,
            "funnel_url": job.funnel_url,
            "progress_step": job.progress_step,
            "error_message": job.error_message,
            "updated_at": job.updated_at,
        }

    async def active_form(self) -> dict[str, Any]:
        row = await form_defs.serve_active_def(
            self.db, self.scope.organization_id, self.scope.organization.parent_org_id
        )
        return def_payload(row)

    async def get_form_def(self) -> dict[str, Any]:
        self._require_admin()
        row = await form_defs.serve_active_def(
            self.db, self.scope.organization_id, self.scope.organization.parent_org_id
        )
        return def_payload(row, operator=True)

    async def put_form_def(self, questions: list) -> dict[str, Any]:
        self._require_admin()
        error = form_defs.validate_questions(questions)
        if error:
            raise InvalidInput(error)
        row = await form_defs.put_questions(
            self.db, self.scope.organization_id, questions, actor=f"user:{self.scope.user_id}"
        )
        return def_payload(row, operator=True)

    def settings(self) -> dict[str, Any]:
        return merged_onboarding_settings(self.scope.organization.settings)

    async def patch_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        self._require_admin()
        error = validate_onboarding_patch(updates)
        if error:
            raise InvalidInput(error)
        self.scope.organization.settings = apply_onboarding_patch(
            self.scope.organization.settings, updates
        )
        await self.db.flush()
        return merged_onboarding_settings(self.scope.organization.settings)

    async def brief(self) -> dict[str, Any]:
        from src.services.onboarding_brief import build_brief, company_name, intake_has_answers

        row = await self._get_row()
        data = (row.data if row else {}) or {}
        if not intake_has_answers(data):
            return {"has_intake": False, "business_name": None, "summary": None, "raw": None}
        brief = await build_brief(data, org_id=self.scope.organization_id)
        return {
            "has_intake": True,
            "business_name": company_name(data),
            "summary": brief.get("summary") or None,
            "raw": brief.get("raw") or None,
        }
