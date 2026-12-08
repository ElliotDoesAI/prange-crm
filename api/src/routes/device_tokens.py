from __future__ import annotations
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.routes._http import bind_scope, http_errors
from src.services.collaboration import device_tokens as device_tokens_app

router = APIRouter(prefix="/device-tokens", tags=["device-tokens"])


class DeviceTokenRegister(BaseModel):
    expo_push_token: str = Field(min_length=1, max_length=255)
    platform: str = Field(default="unknown", max_length=16)


@router.post("", status_code=201)
async def register_device_token(
    body: DeviceTokenRegister,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await device_tokens_app(bind_scope(db, org)).register(
            body.expo_push_token, body.platform
        )


@router.delete("/{expo_push_token}", status_code=204)
async def unregister_device_token(
    expo_push_token: str,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await device_tokens_app(bind_scope(db, org)).unregister(expo_push_token)
