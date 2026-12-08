from __future__ import annotations
import logging
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.database import get_db, get_db_public
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.creative import form_public as form_public_app
from src.services.creative import forms as forms_app

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/forms", tags=["forms"], dependencies=[Depends(require_not_client)])
public_router = APIRouter(prefix="/public/forms", tags=["forms-public"])
_EMBED_JS_PATH = Path(__file__).resolve().parent.parent / "static" / "form-embed.js"
_embed_js_cache: str | None = None


def _load_embed_js() -> str:
    global _embed_js_cache
    if _embed_js_cache is None:
        try:
            _embed_js_cache = _EMBED_JS_PATH.read_text(encoding="utf-8")
        except Exception:
            logger.exception("form_embed.loader_read_failed path=%s", _EMBED_JS_PATH)
            _embed_js_cache = "/* crm form embed unavailable */"
    return _embed_js_cache


class FormIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class FormUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    status: str | None = None
    form_schema: dict | None = Field(default=None, alias="schema")
    settings: dict | None = None


class SubmissionsQuery(BaseModel):
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
    status: str | None = None


_VALUE_MAX = 2000
_VALUES_MAX_KEYS = 60
_LIST_MAX = 50
_UTM_MAX_KEYS = 20
_UTM_VALUE_MAX = 500


class SubmitIn(BaseModel):
    values: dict[str, str | list[str]] = Field(default_factory=dict)
    utm: dict[str, str] | None = None
    page_url: str | None = Field(default=None, max_length=500)
    hp: str | None = Field(default=None, max_length=200)

    @field_validator("values")
    @classmethod
    def _cap_values(cls, v: dict) -> dict:
        if len(v) > _VALUES_MAX_KEYS:
            raise ValueError(f"too many fields (max {_VALUES_MAX_KEYS})")
        for k, val in v.items():
            if len(str(k)) > 128:
                raise ValueError("field key too long")
            if isinstance(val, str):
                if len(val) > _VALUE_MAX:
                    raise ValueError(f"value for {k!r} exceeds {_VALUE_MAX} chars")
            elif isinstance(val, list):
                if len(val) > _LIST_MAX:
                    raise ValueError(f"too many values for {k!r} (max {_LIST_MAX})")
                for el in val:
                    if not isinstance(el, str) or len(el) > _VALUE_MAX:
                        raise ValueError(f"value element for {k!r} invalid")
        return v

    @field_validator("utm")
    @classmethod
    def _cap_utm(cls, v: dict | None) -> dict | None:
        if v is None:
            return v
        if len(v) > _UTM_MAX_KEYS:
            raise ValueError(f"too many utm keys (max {_UTM_MAX_KEYS})")
        clean: dict[str, str] = {}
        for k, val in v.items():
            if len(str(k)) > 64:
                raise ValueError("utm key too long")
            sval = str(val)
            if len(sval) > _UTM_VALUE_MAX:
                raise ValueError(f"utm value for {k!r} too long")
            clean[str(k)] = sval
        return clean


@router.get("")
async def list_forms(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).list()


@router.post("", status_code=201)
async def create_form(
    body: FormIn, ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).create(body.name)


@router.get("/{form_id}")
async def get_form(
    form_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).get(form_id)


@router.put("/{form_id}")
async def update_form(
    form_id: uuid.UUID,
    body: FormUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).update(
            form_id, body.model_dump(exclude_unset=True, by_alias=True)
        )


@router.post("/{form_id}/publish")
async def publish_form(
    form_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).publish(form_id)


@router.post("/{form_id}/unpublish")
async def unpublish_form(
    form_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).unpublish(form_id)


@router.delete("/{form_id}")
async def delete_form(
    form_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).delete(form_id)


@router.get("/{form_id}/submissions")
async def get_submissions(
    form_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).submissions(
            form_id, limit=limit, offset=offset, status=status
        )


@router.get("/{form_id}/analytics")
async def get_analytics(
    form_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=365),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await forms_app(bind_scope(db, ctx)).analytics(form_id, days=days)


@public_router.get("/embed.js")
async def embed_js() -> Response:
    """Return the script that embeds the hosted form in an iframe."""
    raw = _load_embed_js()
    substituted = raw.replace("__APP_BASE_URL__", (app_settings.app_base_url or "").rstrip("/"))
    return Response(
        content=substituted,
        media_type="application/javascript",
        headers={"Cache-Control": "public, max-age=300"},
    )


@public_router.get("/{slug}")
async def public_get_form(slug: str, db: AsyncSession = Depends(get_db_public)) -> dict:
    with http_errors():
        return await form_public_app(db).get(slug)


@public_router.post("/{slug}/submit")
async def public_submit(
    slug: str, body: SubmitIn, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await form_public_app(db).submit(
            slug,
            values=body.values,
            utm=body.utm,
            page_url=body.page_url,
            hp=body.hp,
        )


@public_router.get("/{slug}/qr.svg")
async def public_qr(slug: str, db: AsyncSession = Depends(get_db_public)) -> Response:
    with http_errors():
        svg = await form_public_app(db).qr_svg(slug)
    return Response(
        content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"}
    )


enforce_module(router, "ads_media")
