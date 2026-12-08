from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Tenant
from src.core.models.marketing import TriggerLink
from src.core.scope import Scope
from src.services import qr
from src.services import trigger_links as svc
from src.services._errors import Conflict, NotFound


class TriggerLinkWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _require_link(self, link_id: uuid.UUID) -> TriggerLink:
        link = await svc.load_link(self.db, link_id, org_id=self.scope.organization_id)
        if link is None:
            raise NotFound("trigger link not found")
        return link

    async def list(self, q: str | None) -> list[dict[str, Any]]:
        return await svc.list_links_with_counts(self.db, self.scope.organization_id, q=q)

    async def create(self, *, name: str, destination_url: str) -> dict[str, Any]:
        slug = await svc.mint_slug(self.db, self.scope.organization_id, name)
        link = TriggerLink(
            org_id=self.scope.organization_id,
            name=name,
            slug=slug,
            code=svc.mint_code(),
            destination_url=destination_url,
            created_by="system",
            updated_by="system",
        )
        self.db.add(link)
        await self.db.flush()
        return svc.link_to_dict(link)

    async def update(
        self, link_id: uuid.UUID, *, name: str | None, destination_url: str | None
    ) -> dict[str, Any]:
        link = await self._require_link(link_id)
        if name is not None:
            link.name = name
        if destination_url is not None:
            link.destination_url = destination_url
        link.updated_by = "system"
        await self.db.flush()
        await self.db.refresh(link)
        return svc.link_to_dict(link)

    async def delete(self, link_id: uuid.UUID, *, force: bool) -> dict[str, Any]:
        link = await self._require_link(link_id)
        if not force:
            tenant = (
                await self.db.execute(
                    select(Tenant).where(Tenant.org_id == self.scope.organization_id)
                )
            ).scalar_one_or_none()
            used_in = svc.usage_scan(tenant, link)
            if used_in:
                raise Conflict({"used_in": used_in})
        await self.db.delete(link)
        await self.db.flush()
        return {"deleted": True, "id": str(link_id)}

    async def analytics(self, link_id: uuid.UUID, *, days: int) -> dict[str, Any]:
        link = await self._require_link(link_id)
        return await svc.link_analytics(self.db, link, days=days)


class TriggerLinkRedirect:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _require_by_code(self, code: str) -> TriggerLink:
        link = await svc.load_by_code(self.db, code)
        if link is None:
            raise NotFound("link not found")
        return link

    async def click(self, code: str) -> str:
        link = await self._require_by_code(code)
        await svc.record_click(self.db, link)
        return link.destination_url

    async def head(self, code: str) -> str:
        link = await self._require_by_code(code)
        return link.destination_url

    async def qr_svg(self, code: str) -> str:
        link = await self._require_by_code(code)
        return qr.svg_for(svc.wrapped_url(link))
