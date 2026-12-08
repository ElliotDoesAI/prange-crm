from __future__ import annotations
import re
import uuid
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db, get_db_public
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.acquisition import trigger_link_redirect as trigger_link_redirect_app
from src.services.acquisition import trigger_links as trigger_links_app

router = APIRouter(
    prefix="/trigger-links", tags=["trigger-links"], dependencies=[Depends(require_not_client)]
)
redirect_router = APIRouter(tags=["trigger-links-redirect"])
_URL_RE = re.compile("^https?://", re.IGNORECASE)


class LinkIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    destination_url: str = Field(min_length=1, max_length=2000)

    @field_validator("destination_url")
    @classmethod
    def _valid_url(cls, v: str) -> str:
        v = v.strip()
        if not _URL_RE.match(v):
            raise ValueError("destination_url must be http(s)")
        return v


class LinkUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    destination_url: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("destination_url")
    @classmethod
    def _valid_url(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not _URL_RE.match(v):
            raise ValueError("destination_url must be http(s)")
        return v


@router.get("")
async def list_links(
    q: str | None = Query(default=None, max_length=200),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await trigger_links_app(bind_scope(db, ctx)).list(q)


@router.post("", status_code=201)
async def create_link(
    body: LinkIn, ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await trigger_links_app(bind_scope(db, ctx)).create(
            name=body.name, destination_url=body.destination_url
        )


@router.put("/{link_id}")
async def update_link(
    link_id: uuid.UUID,
    body: LinkUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    data = body.model_dump(exclude_unset=True)
    with http_errors():
        return await trigger_links_app(bind_scope(db, ctx)).update(
            link_id, name=data.get("name"), destination_url=data.get("destination_url")
        )


@router.delete("/{link_id}")
async def delete_link(
    link_id: uuid.UUID,
    force: bool = Query(default=False),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await trigger_links_app(bind_scope(db, ctx)).delete(link_id, force=force)


@router.get("/{link_id}/analytics")
async def get_analytics(
    link_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=365),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await trigger_links_app(bind_scope(db, ctx)).analytics(link_id, days=days)


@redirect_router.get("/l/{code}")
async def redirect_click(
    code: str,
    db: AsyncSession = Depends(get_db_public),
) -> RedirectResponse:
    with http_errors():
        url = await trigger_link_redirect_app(db).click(code)
    return RedirectResponse(url=url, status_code=302, headers={"Cache-Control": "no-store"})


@redirect_router.head("/l/{code}")
async def redirect_head(code: str, db: AsyncSession = Depends(get_db_public)) -> RedirectResponse:
    with http_errors():
        url = await trigger_link_redirect_app(db).head(code)
    return RedirectResponse(url=url, status_code=302, headers={"Cache-Control": "no-store"})


@redirect_router.get("/l/{code}/qr.svg")
async def redirect_qr(code: str, db: AsyncSession = Depends(get_db_public)) -> Response:
    with http_errors():
        svg = await trigger_link_redirect_app(db).qr_svg(code)
    return Response(
        content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"}
    )


enforce_module(router, "attribution")
