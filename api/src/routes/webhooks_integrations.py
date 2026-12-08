from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import CallerClass, settings
from src.core.database import get_db_context, get_db_public
from src.routes._http import http_errors
from src.services.customer_engagement import integrations as integration_app

router = APIRouter(tags=["integrations"])


class FunnelLead(BaseModel):
    location_id: str
    event_id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    attribution: dict | None = None
    quiz: dict | None = None
    notes: str | None = None
    test: bool = False


class BridgeCallEvent(BaseModel):
    location_id: str
    call_control_id: str
    event: str
    direction: str | None = None
    contact_id: str | None = None
    status: str | None = None
    duration_sec: int | None = None
    transcript: str | None = None
    ai_summary: str | None = None
    disposition: str | None = None
    hangup_cause: str | None = None
    from_number: str | None = None
    to_number: str | None = None
    rep_user_id: str | None = None
    rep_name: str | None = None
    rep_email: str | None = None


class IdentityOut(BaseModel):
    contact_id: uuid.UUID
    org_id: uuid.UUID
    location_id: str | None = None
    attribution: dict | None = None
    created_at: str | None = None


def _check_secret(provided: str | None) -> None:
    if not settings.verify_caller_secret(CallerClass.INTEGRATION_HOOK, provided):
        raise HTTPException(status_code=401, detail="bad shared secret")


@router.post("/webhooks/funnel-lead")
async def funnel_lead(
    payload: FunnelLead,
    db: AsyncSession = Depends(get_db_public),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await integration_app(db).ingest_funnel_lead(payload)


@router.post("/webhooks/bridge-call")
async def bridge_call(
    payload: BridgeCallEvent,
    db: AsyncSession = Depends(get_db_public),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await integration_app(db).ingest_bridge_call(payload)


@router.get("/integrations/contacts/by-identity", response_model=IdentityOut)
async def contact_by_identity(
    email: str | None = Query(default=None),
    phone: str | None = Query(default=None),
    location_id: str | None = Query(default=None),
    org_id: uuid.UUID | None = Query(default=None),
    x_crm_secret: str | None = Header(default=None),
) -> IdentityOut:
    _check_secret(x_crm_secret)
    if not location_id and org_id is None:
        raise HTTPException(status_code=400, detail="org_required")
    resolved: uuid.UUID
    if location_id:
        async with get_db_context(system="webhooks.location_lookup") as public:
            with http_errors():
                resolved = await integration_app(public).org_id_for_location(location_id)
        if org_id is not None and org_id != resolved:
            raise HTTPException(status_code=400, detail="org_mismatch")
    else:
        if org_id is None:
            raise HTTPException(status_code=400, detail="org_required")
        async with get_db_context(system="webhooks.org_lookup") as public:
            with http_errors():
                resolved = await integration_app(public).resolve_org(org_id)
    async with get_db_context(rls_org_id=resolved) as scoped:
        with http_errors():
            row = await integration_app(scoped).contact_by_identity(
                org_id=resolved, email=email, phone=phone
            )
    return IdentityOut(**row)
