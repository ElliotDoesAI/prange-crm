from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.permissions import enforce_module
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.tenancy import AGENCY_ORG_ID
from src.routes._http import http_errors
from src.services.administration import provisioning as provisioning_app

router = APIRouter(prefix="/provisioning", tags=["provisioning"])


def _is_agency(ctx: OrgContext) -> bool:
    return ctx.org.id == AGENCY_ORG_ID or ctx.org.org_type in ("agency", "platform")


@router.post("/orgs/{org_id}/run")
async def run(
    org_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if ctx.org.id != org_id or getattr(ctx.member, "role", None) not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="A managing workspace is required.")
    with http_errors():
        return await provisioning_app(db).run(org_id)


@router.get("/orgs/{org_id}/status")
async def status(
    org_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if ctx.org.id != org_id:
        raise HTTPException(status_code=403, detail="not your org")
    with http_errors():
        return await provisioning_app(db).status(org_id)


enforce_module(router, "settings")
