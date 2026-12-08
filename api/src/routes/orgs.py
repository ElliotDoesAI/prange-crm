import uuid
from datetime import datetime
from typing import Any
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.permissions import enforce_module
from src.core.database import get_db
from src.core.dependencies import (
    CurrentUser,
    OrgContext,
    get_current_org,
    get_current_user,
    get_db_user_scoped,
)
from src.routes._http import bind_scope, http_errors
from src.routes._retired import refuse_retired
from src.services.administration import domains as domains_app
from src.services.administration import org_directory as org_directory_app
from src.services.administration import orgs as orgs_app

router = APIRouter(prefix="/orgs", tags=["orgs"])


class OrgSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: str
    parent_org_id: uuid.UUID | None = None
    org_type: str = "client"
    is_agency: bool = False
    is_client: bool = False
    assigned_data_only: bool = False
    timezone: str = "UTC"
    effective_logo_url: str | None = None
    effective_branding: dict[str, Any] | None = None
    deactivated_at: datetime | None = None


class CreateOrgRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class RenameOrgRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class CreateOrgResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    parent_org_id: uuid.UUID | None = None
    location_id: str


class TenantResponse(BaseModel):
    location_id: str
    primary_number: str | None = None
    sms_number: str | None = None


class DeleteOrgRequest(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=255)


class ClientWindowBody(BaseModel):
    nav: list[str] = Field(default_factory=list)
    enabled: bool = True


class TimezoneRequest(BaseModel):
    timezone: str = Field(min_length=1, max_length=64)


class ChatWidgetBody(BaseModel):
    enabled: bool = False
    business_name: str = Field(default="", max_length=120)
    greeting: str = Field(default="", max_length=400)
    ack: str = Field(default="", max_length=400)
    accent_color: str = Field(default="#16a34a", max_length=9)
    require_phone: bool = True


class RebillingPolicyBody(BaseModel):
    enabled: bool = False
    mode: str = Field(default="percent")
    percent_bps: int = Field(default=0, ge=0, le=10000)
    flat_cents: int = Field(default=0, ge=0)
    min_cents: int = Field(default=0, ge=0)
    max_cents: int | None = Field(default=None, ge=0)


class BrandingBody(BaseModel):
    product_name: str | None = Field(default=None, max_length=80)
    logo_url: str | None = Field(default=None, max_length=2000)
    logo_url_light: str | None = Field(default=None, max_length=2000)
    favicon_url: str | None = Field(default=None, max_length=2000)
    accent_color: str | None = Field(default=None, max_length=9)
    custom_domain: str | None = Field(default=None, max_length=255)


class ClaimDomainRequest(BaseModel):
    host: str = Field(min_length=1, max_length=255)


class CalendarProvisionBody(BaseModel):
    tier: str = Field(default="quote")
    staff_user_ids: list[uuid.UUID] = Field(default_factory=list)
    business_hours: list[dict] = Field(default_factory=list)
    timezone: str = Field(default="UTC", max_length=64)
    estimate_visits_per_day: int | None = Field(default=None, ge=1, le=1000)
    event_label: str | None = Field(default=None, max_length=200)


@router.get("")
async def list_orgs(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db_user_scoped)
) -> list[OrgSummary]:
    with http_errors():
        rows = await org_directory_app(db, user).list_memberships()
    return [OrgSummary.model_validate(row) for row in rows]


@router.get("/clients")
async def list_client_orgs(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[OrgSummary]:
    with http_errors():
        rows = await orgs_app(bind_scope(db, org)).list_clients()
    return [OrgSummary.model_validate(row) for row in rows]


@router.post("")
async def create_org(
    body: CreateOrgRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> CreateOrgResponse:
    with http_errors():
        created = await orgs_app(bind_scope(db, org)).create(body.name)
    return CreateOrgResponse.model_validate(created)


@router.post("/signup-agency")
async def signup_agency(request: Request) -> None:
    refuse_retired(request)


@router.patch("/{org_id}")
async def rename_org(
    org_id: uuid.UUID,
    body: RenameOrgRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> OrgSummary:
    with http_errors():
        row = await org_directory_app(db, user).rename(org_id, body.name)
    return OrgSummary.model_validate(row)


@router.delete("/{org_id}")
async def delete_org(
    org_id: uuid.UUID,
    body: DeleteOrgRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).delete(org_id, body.confirm_name)


@router.post("/{org_id}/restore")
async def restore_org(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> OrgSummary:
    with http_errors():
        row = await org_directory_app(db, user).restore(org_id)
    return OrgSummary.model_validate(row)


@router.get("/{org_id}/tenant")
async def get_org_tenant(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> TenantResponse:
    """Return a subaccount's tenant row if the user is a member of that org."""
    with http_errors():
        row = await org_directory_app(db, user).tenant(org_id)
    return TenantResponse.model_validate(row)


@router.put("/{org_id}/timezone")
async def set_org_timezone(
    org_id: uuid.UUID,
    body: TimezoneRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).set_timezone(org_id, body.timezone)


@router.get("/{org_id}/client-window")
async def get_client_window(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).get_client_window(org_id)


@router.put("/{org_id}/client-window")
async def put_client_window(
    org_id: uuid.UUID,
    body: ClientWindowBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).put_client_window(
            org_id, nav=body.nav, enabled=body.enabled
        )


@router.get("/{org_id}/chat-widget")
async def get_chat_widget(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).get_chat_widget(org_id)


@router.put("/{org_id}/chat-widget")
async def put_chat_widget(
    org_id: uuid.UUID,
    body: ChatWidgetBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).put_chat_widget(org_id, body)


@router.get("/{org_id}/rebilling")
async def get_rebilling_policy(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).get_rebilling(org_id)


@router.put("/{org_id}/rebilling")
async def put_rebilling_policy(
    org_id: uuid.UUID,
    body: RebillingPolicyBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).put_rebilling(org_id, body.model_dump())


@router.get("/{org_id}/branding")
async def get_branding(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).get_branding(org_id)


@router.put("/{org_id}/branding")
async def put_branding(
    org_id: uuid.UUID,
    body: BrandingBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).put_branding(org_id, body)


@router.post("/{org_id}/domain/claim")
async def claim_domain(
    org_id: uuid.UUID,
    body: ClaimDomainRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await domains_app(db, user).claim(org_id, body.host)


@router.post("/{org_id}/domain/verify")
async def verify_domain(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await domains_app(db, user).verify(org_id)


@router.delete("/{org_id}/domain")
async def remove_domain(
    org_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await domains_app(db, user).remove(org_id)


@router.post("/{org_id}/branding/upload")
async def upload_branding_asset(
    org_id: uuid.UUID,
    slot: str = Form(...),
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        data = await file.read()
        return await org_directory_app(db, user).upload_branding(
            org_id,
            slot=slot,
            data=data,
            content_type=file.content_type or "application/octet-stream",
            filename=file.filename,
        )


@router.post("/{org_id}/calendar/provision")
async def provision_calendar(
    org_id: uuid.UUID,
    body: CalendarProvisionBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await org_directory_app(db, user).provision_calendar(org_id, body)


enforce_module(router, "settings")
