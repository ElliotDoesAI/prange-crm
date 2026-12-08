from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.decision_support import reputation as reputation_app

router = APIRouter(tags=["reputation"])


class ConfigBody(BaseModel):
    place_id: str | None = Field(default=None, max_length=255)
    review_url: str | None = Field(default=None, max_length=500)
    request_template: str | None = Field(default=None, max_length=2000)
    auto_send: bool | None = Field(default=None)
    auto_channel: str | None = Field(default=None, max_length=16)
    auto_template: str | None = Field(default=None, max_length=2000)
    dedupe_days: int | None = Field(default=None, ge=0, le=3650)


class ConfigOut(BaseModel):
    place_id: str
    review_url: str
    request_template: str
    configured: bool
    auto_send: bool
    auto_channel: str
    auto_template: str
    dedupe_days: int


class RequestBody(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    channel: str = Field(default="sms")
    template: str | None = Field(default=None, max_length=2000)


class RequestOut(BaseModel):
    drafted: int
    skipped: list[str]
    review_url: str


def _config_out(cfg: dict) -> ConfigOut:
    return ConfigOut(
        place_id=cfg["place_id"],
        review_url=cfg["review_url"],
        request_template=cfg["request_template"],
        configured=cfg["configured"],
        auto_send=cfg["auto_send"],
        auto_channel=cfg["auto_channel"],
        auto_template=cfg["auto_template"],
        dedupe_days=cfg["dedupe_days"],
    )


@router.get("/reputation/config", response_model=ConfigOut)
async def get_config(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> ConfigOut:
    with http_errors():
        return _config_out(reputation_app(bind_scope(db, org)).config())


@router.put("/reputation/config", response_model=ConfigOut)
async def put_config(
    body: ConfigBody, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> ConfigOut:
    with http_errors():
        cfg = await reputation_app(bind_scope(db, org)).put_config(
            body.model_dump(exclude_unset=True)
        )
    return _config_out(cfg)


@router.get("/reputation/overview")
async def get_overview(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await reputation_app(bind_scope(db, org)).overview()


@router.get("/reputation/requests")
async def list_requests(
    limit: int = Query(default=100, ge=1, le=500),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reputation_app(bind_scope(db, org)).list_requests(limit=limit)


@router.post("/reputation/requests", response_model=RequestOut)
async def create_requests(
    body: RequestBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> RequestOut:
    with http_errors():
        result = await reputation_app(bind_scope(db, org)).create_requests(
            contact_ids=body.contact_ids, channel=body.channel, template=body.template
        )
    return RequestOut(**result)


@router.get("/reputation/reviews")
async def list_reviews(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return reputation_app(bind_scope(db, org)).list_reviews()


enforce_module(router, "reporting")
