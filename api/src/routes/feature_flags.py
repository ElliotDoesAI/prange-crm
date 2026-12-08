from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import require
from src.core.scoping import is_reseller
from src.routes._http import bind_scope, http_errors
from src.services.administration import feature_flags as flags_app
from src.services.administration import read_flags

router = APIRouter(prefix="/feature-flags", tags=["feature-flags"])


def _require_reseller(org: OrgContext) -> None:
    if not is_reseller(org.org):
        raise HTTPException(status_code=403, detail="A managing workspace is required to change feature settings.")


class PutFlagsRequest(BaseModel):
    overrides: dict[str, bool]
    target_org_id: uuid.UUID | None = None


@router.get("")
async def get_feature_flags(org: OrgContext = Depends(get_current_org)) -> dict:
    return read_flags(org.org)


@router.put("", dependencies=[Depends(require("settings", "edit"))])
async def put_feature_flags(
    body: PutFlagsRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_reseller(org)
    with http_errors():
        return await flags_app(bind_scope(db, org)).put_overrides(
            body.overrides, body.target_org_id
        )
