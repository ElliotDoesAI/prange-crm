from __future__ import annotations
import uuid
from typing import Any
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.services import actor as actor_service
from src.services import suppression as suppression_app
from src.services.suppression import (
    ContactNotFound,
    InvalidSuppressionValue,
    NoActiveSuppression,
    SuppressionError,
)

router = APIRouter(prefix="/suppression", tags=["suppression"])
_STATUS = {InvalidSuppressionValue: 422, ContactNotFound: 404, NoActiveSuppression: 404}


class SuppressionIn(BaseModel):
    kind: str
    value: str
    reason: str | None = None
    contact_id: uuid.UUID | None = None


class ConsentIn(BaseModel):
    contact_id: uuid.UUID
    channel: str
    status: str
    destination: str | None = Field(None, max_length=320)
    source: str | None = Field(None, max_length=300, description="How staff obtained consent")
    note: str | None = None


def _actor(org: OrgContext, x_actor: str | None) -> str:
    return actor_service.request_actor(org.user.user_id, x_actor)


def _http_error(exc: SuppressionError) -> Any:
    from fastapi import HTTPException

    raise HTTPException(status_code=_STATUS.get(type(exc), 500), detail=exc.detail) from exc


@router.post("/add")
async def add_suppression(
    body: SuppressionIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    try:
        return await suppression_app.add_suppression(
            db,
            org_id=org.org.id,
            kind=body.kind,
            value=body.value,
            reason=body.reason,
            actor=_actor(org, x_actor),
            contact_id=body.contact_id,
        )
    except SuppressionError as exc:
        _http_error(exc)


@router.post("/lift")
async def lift_suppression(
    body: SuppressionIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    try:
        return await suppression_app.lift_suppression(
            db,
            org_id=org.org.id,
            kind=body.kind,
            value=body.value,
            reason=body.reason,
            actor=_actor(org, x_actor),
            contact_id=body.contact_id,
        )
    except SuppressionError as exc:
        _http_error(exc)


@router.post("/consent")
async def record_consent(
    body: ConsentIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await suppression_app.record_consent(
            db,
            org_id=org.org.id,
            contact_id=body.contact_id,
            channel=body.channel,
            status=body.status,
            expected_destination=body.destination,
            source=body.source,
            note=body.note,
            actor=actor_service.for_user(org.user.user_id),
        )
    except SuppressionError as exc:
        _http_error(exc)


@router.get("/evidence/{contact_id}")
async def contactability_evidence(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await suppression_app.contactability_evidence(
            db, org_id=org.org.id, contact_id=contact_id
        )
    except SuppressionError as exc:
        _http_error(exc)


from src.core.permissions import enforce_client_wall

enforce_module(router, "conversations", overrides={"/lift": "settings"})
enforce_client_wall(router, allow={"/add"})
