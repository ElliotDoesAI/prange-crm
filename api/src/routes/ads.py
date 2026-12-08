from __future__ import annotations
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.acquisition import ads as ads_app
from src.services.acquisition import ads_oauth as ads_oauth_app

router = APIRouter(tags=["ads"])


class AdConnectionIn(BaseModel):
    provider: str
    name: str | None = Field(default=None, max_length=255)
    ad_account_id: str | None = None
    page_id: str | None = None
    pixel_id: str | None = None
    instagram_id: str | None = None
    customer_id: str | None = None
    access_token: str | None = None
    config: dict | None = None


class AdConnectionUpdate(BaseModel):
    name: str | None = None
    ad_account_id: str | None = None
    page_id: str | None = None
    pixel_id: str | None = None
    instagram_id: str | None = None
    customer_id: str | None = None
    access_token: str | None = None
    status: str | None = None
    config: dict | None = None


class MetaSelectIn(BaseModel):
    ad_account_id: str
    page_id: str | None = None
    pixel_id: str | None = None
    instagram_id: str | None = None
    name: str | None = Field(default=None, max_length=255)


class GoogleSelectIn(BaseModel):
    customer_id: str
    conversion_action_id: str | None = None
    name: str | None = Field(default=None, max_length=255)


class AdTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    vertical: str | None = None
    provider: str = "meta"
    description: str | None = None
    structure: dict = Field(default_factory=dict)
    active: bool = True


class AdTemplateUpdate(BaseModel):
    name: str | None = None
    vertical: str | None = None
    provider: str | None = None
    description: str | None = None
    structure: dict | None = None
    active: bool | None = None


class AdLaunchIn(BaseModel):
    connection_id: uuid.UUID
    template_id: uuid.UUID | None = None
    provider: str
    name: str | None = Field(default=None, max_length=255)
    budget_cents: int = Field(default=0, ge=0)
    answers: dict = Field(default_factory=dict)
    structure: dict | None = None


class SocialPostIn(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    body: str = ""
    channels: list[dict] = Field(default_factory=list)
    media_urls: list[str] | None = None
    scheduled_at: datetime | None = None
    status: str = "draft"


class SocialPostUpdate(BaseModel):
    title: str | None = None
    body: str | None = None
    channels: list[dict] | None = None
    media_urls: list[str] | None = None
    scheduled_at: datetime | None = None
    status: str | None = None


@router.get("/ads/connections")
async def list_connections(
    provider: str | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).list_connections(provider)


@router.post("/ads/connections", status_code=201)
async def create_connection(
    body: AdConnectionIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).create_connection(body.model_dump())


@router.patch("/ads/connections/{conn_id}")
async def update_connection(
    conn_id: uuid.UUID,
    body: AdConnectionUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).update_connection(
            conn_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/ads/connections/{conn_id}", status_code=204)
async def delete_connection(
    conn_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await ads_app(bind_scope(db, org)).delete_connection(conn_id)


@router.get("/ads/meta/oauth-url")
async def meta_oauth_url(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return ads_app(bind_scope(db, org)).meta_oauth_url()


@router.get("/ads/meta/callback")
async def meta_oauth_callback(
    db: AsyncSession = Depends(get_db),
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    url = await ads_oauth_app(db).meta_callback(code=code, state=state, error=error)
    return RedirectResponse(url=url)


@router.get("/ads/connections/{conn_id}/meta-assets")
async def get_meta_assets(
    conn_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).meta_assets(conn_id)


@router.post("/ads/connections/{conn_id}/meta-select")
async def select_meta_assets(
    conn_id: uuid.UUID,
    body: MetaSelectIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).select_meta_assets(
            conn_id,
            ad_account_id=body.ad_account_id,
            page_id=body.page_id,
            pixel_id=body.pixel_id,
            instagram_id=body.instagram_id,
            name=body.name,
        )


@router.get("/ads/google/oauth-url")
async def google_oauth_url(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return ads_app(bind_scope(db, org)).google_oauth_url()


@router.get("/ads/google/callback")
async def google_oauth_callback(
    db: AsyncSession = Depends(get_db),
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    url = await ads_oauth_app(db).google_callback(code=code, state=state, error=error)
    return RedirectResponse(url=url)


@router.get("/ads/connections/{conn_id}/google-assets")
async def get_google_assets(
    conn_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).google_assets(conn_id)


@router.post("/ads/connections/{conn_id}/google-select")
async def select_google_assets(
    conn_id: uuid.UUID,
    body: GoogleSelectIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).select_google_assets(
            conn_id,
            customer_id=body.customer_id,
            conversion_action_id=body.conversion_action_id,
            name=body.name,
        )


@router.get("/ads/templates")
async def list_templates(
    provider: str | None = None,
    vertical: str | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).list_templates(
            provider=provider, vertical=vertical
        )


@router.post("/ads/templates", status_code=201)
async def create_template(
    body: AdTemplateIn,
    shared: bool = Query(default=False, description="Create a shared template in the managing workspace"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).create_template(body.model_dump(), shared=shared)


@router.patch("/ads/templates/{template_id}")
async def update_template(
    template_id: uuid.UUID,
    body: AdTemplateUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).update_template(
            template_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/ads/templates/{template_id}")
async def delete_template(
    template_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).delete_template(template_id)


@router.post("/ads/launches", status_code=202)
async def create_launch(
    body: AdLaunchIn, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).create_launch(body.model_dump())


@router.get("/ads/launches")
async def list_launches(
    status: str | None = None,
    provider: str | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).list_launches(status=status, provider=provider)


@router.get("/ads/launches/{launch_id}")
async def get_launch(
    launch_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).get_launch(launch_id)


@router.post("/ads/launches/{launch_id}/pause")
async def pause_launch(
    launch_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).pause_launch(launch_id)


@router.get("/social/accounts")
async def list_social_accounts(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).list_social_accounts()


@router.post("/social/accounts/sync")
async def sync_social_accounts(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).sync_social_accounts()


@router.delete("/social/accounts/{account_id}", status_code=204)
async def delete_social_account(
    account_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await ads_app(bind_scope(db, org)).delete_social_account(account_id)


@router.get("/social/posts")
async def list_social_posts(
    status: str | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).list_social_posts(status)


@router.post("/social/posts", status_code=201)
async def create_social_post(
    body: SocialPostIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).create_social_post(body.model_dump())


@router.patch("/social/posts/{post_id}")
async def update_social_post(
    post_id: uuid.UUID,
    body: SocialPostUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await ads_app(bind_scope(db, org)).update_social_post(
            post_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/social/posts/{post_id}", status_code=204)
async def delete_social_post(
    post_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await ads_app(bind_scope(db, org)).delete_social_post(post_id)


enforce_module(router, "ads_media")
