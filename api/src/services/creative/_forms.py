from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.marketing import FORM_STATUSES, Form
from src.core.scope import Scope
from src.services import form_logic
from src.services import forms as svc
from src.services._errors import InvalidInput, NotFound


class FormWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _require(self, form_id: uuid.UUID) -> Form:
        form = await svc.load_form(self.db, form_id, org_id=self.scope.organization_id)
        if form is None:
            raise NotFound("form not found")
        return form

    def detail(self, form: Form) -> dict[str, Any]:
        row = svc.form_to_dict(form)
        row.update(svc.embed_snippets(form))
        return row

    async def list(self) -> list[dict[str, Any]]:
        return await svc.list_forms_with_counts(self.db, self.scope.organization_id)

    async def create(self, name: str) -> dict[str, Any]:
        form = Form(
            org_id=self.scope.organization_id,
            name=name,
            slug=svc.mint_slug(),
            status="draft",
            schema={"steps": [{"id": "step_1", "fields": []}], "logic": []},
            settings=dict(form_logic.DEFAULT_SETTINGS),
            created_by="system",
            updated_by="system",
        )
        self.db.add(form)
        await self.db.flush()
        return self.detail(form)

    async def get(self, form_id: uuid.UUID) -> dict[str, Any]:
        return self.detail(await self._require(form_id))

    async def update(self, form_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        form = await self._require(form_id)
        if "name" in data and data["name"] is not None:
            form.name = data["name"]
        if "status" in data and data["status"] is not None:
            if data["status"] not in FORM_STATUSES:
                raise InvalidInput(f"status must be one of {FORM_STATUSES}")
            form.status = data["status"]
        if "schema" in data and data["schema"] is not None:
            errors = form_logic.validate_schema(data["schema"])
            if errors:
                raise InvalidInput("; ".join(errors))
            form.schema = data["schema"]
        if "settings" in data and data["settings"] is not None:
            errors = form_logic.validate_settings(data["settings"])
            if errors:
                raise InvalidInput("; ".join(errors))
            merged = dict(form.settings or {})
            merged.update(data["settings"])
            form.settings = merged
        form.updated_by = "system"
        await self.db.flush()
        await self.db.refresh(form)
        return self.detail(form)

    async def publish(self, form_id: uuid.UUID) -> dict[str, Any]:
        form = await self._require(form_id)
        errors = form_logic.validate_schema(form.schema)
        if errors:
            raise InvalidInput("; ".join(errors))
        form.status = "published"
        await self.db.flush()
        await self.db.refresh(form)
        return self.detail(form)

    async def unpublish(self, form_id: uuid.UUID) -> dict[str, Any]:
        form = await self._require(form_id)
        form.status = "draft"
        await self.db.flush()
        await self.db.refresh(form)
        return self.detail(form)

    async def delete(self, form_id: uuid.UUID) -> dict[str, Any]:
        form = await self._require(form_id)
        await self.db.delete(form)
        await self.db.flush()
        return {"deleted": True, "id": str(form_id)}

    async def submissions(
        self, form_id: uuid.UUID, *, limit: int, offset: int, status: str | None
    ) -> list[dict[str, Any]]:
        await self._require(form_id)
        rows = await svc.list_submissions(
            self.db, form_id, limit=limit, offset=offset, status=status
        )
        return [svc.submission_to_dict(row) for row in rows]

    async def analytics(self, form_id: uuid.UUID, *, days: int) -> dict[str, Any]:
        form = await self._require(form_id)
        return await svc.form_analytics(self.db, form, days=days)


class FormPublic:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, slug: str) -> dict[str, Any]:
        form = await svc.load_published_by_slug(self.db, slug)
        if form is None:
            raise NotFound("form not found")
        await svc.increment_view_count(self.db, form)
        await self.db.flush()
        return svc.public_form_dict(form)

    async def submit(
        self,
        slug: str,
        *,
        values: dict,
        utm: dict | None,
        page_url: str | None,
        hp: str | None,
    ) -> dict[str, Any]:
        form = await svc.load_published_by_slug(self.db, slug)
        if form is None:
            raise NotFound("form not found")
        return await svc.submit(
            self.db,
            form,
            values=values,
            utm=utm,
            page_url=page_url,
            hp=hp,
        )

    async def qr_svg(self, slug: str) -> str:
        from src.services import qr

        form = await svc.load_form_by_any_slug(self.db, slug)
        if form is None:
            raise NotFound("form not found")
        return qr.svg_for(svc.embed_snippets(form)["hosted_url"])
