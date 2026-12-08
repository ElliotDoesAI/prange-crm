from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.routes._http import bind_scope, http_errors
from src.services.collaboration import health_nudges as health_nudges_app
from src.services.collaboration import notifications as notifications_app

router = APIRouter(prefix="/notifications", tags=["notifications"])


async def _calendar_disconnected(db: AsyncSession, org_id) -> bool:
    return await health_nudges_app(db).calendar_disconnected(org_id)


@router.get("/health")
async def get_health_notifications(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return {"banners": await notifications_app(bind_scope(db, org)).health_banners()}


class MarkReadBody(BaseModel):
    at: datetime | None = None


@router.get("")
async def list_notifications(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await notifications_app(bind_scope(db, org)).list(limit=limit, offset=offset)


@router.get("/unread-count")
async def get_unread_count(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await notifications_app(bind_scope(db, org)).unread_count()


@router.post("/read")
async def mark_notifications_read(
    body: MarkReadBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await notifications_app(bind_scope(db, org)).mark_read(body.at)
