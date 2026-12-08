from __future__ import annotations
import uuid
from datetime import datetime
from typing import Any
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_async_session_factory, get_db
from src.core.dependencies import OrgContext
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.permissions import enforce_module, require
from src.routes._http import bind_scope, http_errors
from src.services._errors import InvalidInput

router = APIRouter(prefix="/action-grants", tags=["action-grants"])


def _authority():
    from src.services import authority as authority_app

    return authority_app


def _sessionmaker(org_id=None):
    return get_async_session_factory(rls_org_id=org_id)


async def require_settings_admin(
    org: OrgContext = Depends(require("settings", "edit")),
) -> OrgContext:
    member = org.member
    if member is None or member.role not in ADMIN_MEMBER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="permission denied: settings.edit"
        )
    return org


class PrepareIn(BaseModel):
    action_class: int = 2
    domain: str = "customer-engagement"
    kinds: list[str] = Field(default_factory=lambda: ["sms"])
    mode: str = "off"
    daily_volume_limit: int | None = None
    expires_at: datetime | None = None


class ModeIn(BaseModel):
    mode: str


class LimitsIn(BaseModel):
    daily_volume_limit: int | None = None
    expires_at: datetime | None = None


class AuthorizationIn(BaseModel):
    authority_role: str
    target_mode: str = "auto"


def _field(row: Any, name: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(name, default)
    return getattr(row, name, default)


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _as_iso(value: Any) -> str | None:
    if value is None:
        return None
    iso = getattr(value, "isoformat", None)
    if callable(iso):
        return iso()
    return str(value)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (set, tuple)):
        return list(value)
    return [value]


def _grant_out(row: Any) -> dict:
    return {
        "id": _as_str(_field(row, "id")),
        "org_id": _as_str(_field(row, "org_id")),
        "domain": _field(row, "domain"),
        "action_class": _field(row, "action_class"),
        "kinds": _as_list(_field(row, "kinds")),
        "mode": _field(row, "mode"),
        "daily_volume_limit": _field(row, "daily_volume_limit"),
        "expires_at": _as_iso(_field(row, "expires_at")),
        "policy_version": _field(row, "policy_version"),
        "required_connections": _as_list(_field(row, "required_connections")),
        "activated_at": _as_iso(_field(row, "activated_at")),
        "paused_at": _as_iso(_field(row, "paused_at")),
        "revoked_at": _as_iso(_field(row, "revoked_at")),
    }


def _refuse_prepare(body: PrepareIn) -> None:
    if body.mode == "auto" or body.mode not in {"off", "draft"}:
        raise InvalidInput("prepare cannot create an auto grant")
    if body.action_class != 2:
        raise InvalidInput("v1 adapter only accepts action_class 2")
    if body.domain != "customer-engagement":
        raise InvalidInput("v1 adapter only accepts domain customer-engagement")
    if set(body.kinds) != {"sms"}:
        raise InvalidInput("v1 adapter only accepts kind sms")


@router.get("/")
async def list_grants(
    org: OrgContext = Depends(require("settings", "view")),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        rows = await _authority().list_grants(db, scope.organization_id)
    return {"grants": [_grant_out(row) for row in rows or []]}


@router.get("/{id}")
async def get_grant(
    id: uuid.UUID,
    org: OrgContext = Depends(require("settings", "view")),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    """Return one action grant by id."""
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/", status_code=201, dependencies=[Depends(require("settings", "edit"))])
async def prepare_grant(
    body: PrepareIn,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        _refuse_prepare(body)
        scope = bind_scope(db, org, actor_override=x_actor)
        grant_id = await _authority().prepare_grant(
            db,
            org_id=scope.organization_id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
            mode=body.mode,
            action_class=body.action_class,
            domain=body.domain,
            kinds=set(body.kinds),
            daily_volume_limit=body.daily_volume_limit,
            expires_at=body.expires_at,
        )
        row = await _authority().get_grant(db, scope.organization_id, grant_id)
    return _grant_out(row)


@router.post("/{id}/mode", dependencies=[Depends(require("settings", "edit"))])
async def set_mode(
    id: uuid.UUID,
    body: ModeIn,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().set_mode(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
            mode=body.mode,
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/{id}/pause", dependencies=[Depends(require("settings", "edit"))])
async def pause_grant(
    id: uuid.UUID,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().pause(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/{id}/resume", dependencies=[Depends(require("settings", "edit"))])
async def resume_grant(
    id: uuid.UUID,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().resume(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/{id}/revoke", dependencies=[Depends(require("settings", "edit"))])
async def revoke_grant(
    id: uuid.UUID,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().revoke(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/{id}/limits", dependencies=[Depends(require("settings", "edit"))])
async def set_limits(
    id: uuid.UUID,
    body: LimitsIn,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        limit_kwargs: dict[str, object] = {}
        if "daily_volume_limit" in body.model_fields_set:
            limit_kwargs["daily_volume_limit"] = body.daily_volume_limit
        if "expires_at" in body.model_fields_set:
            limit_kwargs["expires_at"] = body.expires_at
        await _authority().set_limits(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            actor_role=scope.viewer.role,
            **limit_kwargs,
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post(
    "/{id}/authorizations", status_code=201, dependencies=[Depends(require("settings", "edit"))]
)
async def record_authorization(
    id: uuid.UUID,
    body: AuthorizationIn,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().record_authorization(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            authority_role=body.authority_role,
            target_mode=body.target_mode,
            sessionmaker=_sessionmaker(scope.organization_id),
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


@router.post("/{id}/activate", dependencies=[Depends(require("settings", "edit"))])
async def activate_grant(
    id: uuid.UUID,
    org: OrgContext = Depends(require_settings_admin),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    with http_errors():
        scope = bind_scope(db, org, actor_override=x_actor)
        await _authority().activate(
            db,
            org_id=scope.organization_id,
            grant_id=id,
            actor_id=scope.user_id,
            sessionmaker=_sessionmaker(scope.organization_id),
        )
        row = await _authority().get_grant(db, scope.organization_id, id)
    return _grant_out(row)


enforce_module(router, "settings")
