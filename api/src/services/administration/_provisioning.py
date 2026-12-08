from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import Organization
from src.services._errors import NotFound

from src.services.provision import provision_org
from src.core.models.crm import Tenant


class ProvisioningWorkflows:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def run(self, org_id: uuid.UUID) -> dict[str, Any]:
        if await self.db.get(Organization, org_id) is None:
            raise NotFound("Organization not found")
        tenant = await provision_org(self.db, org_id=org_id)
        return {"org_id": str(org_id), "provisioned": True, "location_id": tenant.location_id}

    async def status(self, org_id: uuid.UUID) -> dict[str, Any]:
        tenant = await self.db.scalar(select(Tenant).where(Tenant.org_id == org_id))
        return {"org_id": str(org_id), "provisioned": tenant is not None}
