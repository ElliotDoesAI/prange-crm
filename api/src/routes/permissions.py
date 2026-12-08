import uuid
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import CurrentUser, OrgContext, get_current_org, get_current_user
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.administration import permissions as permissions_app
from src.services.administration import user_prefs as prefs_app

router = APIRouter(tags=["permissions"])
_ADMIN_ROLES = ADMIN_MEMBER_ROLES


def _require_admin(org: OrgContext) -> None:
    if org.member.role not in _ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="only owners/admins can manage permissions",
        )


class PermissionCell(BaseModel):
    enabled: bool = True
    view: bool = True
    edit: bool = False


class PermissionSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    role_kind: str = Field(default="account_user")
    matrix: dict[str, PermissionCell] = Field(default_factory=dict)


class PermissionSetUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    role_kind: str | None = None
    matrix: dict[str, PermissionCell] | None = None


class CloneRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MemberPermissionUpdate(BaseModel):
    permission_set_id: uuid.UUID | None = None
    assigned_data_only: bool | None = None
    is_client: bool | None = None


class ImpersonateRequest(BaseModel):
    org_id: uuid.UUID
    user_id: uuid.UUID | None = None


class PrefsBody(BaseModel):
    prefs: dict[str, Any] = Field(default_factory=dict)


@router.get("/me")
async def whoami(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await permissions_app(bind_scope(db, org)).whoami(org.user.email)


@router.get("/me/prefs")
async def get_my_prefs(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await prefs_app(db, user.user_id).get()


@router.put("/me/prefs")
async def put_my_prefs(
    body: PrefsBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await prefs_app(db, user.user_id).put(body.prefs)


@router.get("/permission-sets")
async def list_permission_sets(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    with http_errors():
        return await permissions_app(bind_scope(db, org)).list_sets()


@router.post("/permission-sets", status_code=201, dependencies=[Depends(require_not_client)])
async def create_permission_set(
    body: PermissionSetCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).create_set(
            name=body.name,
            description=body.description,
            role_kind=body.role_kind,
            matrix=body.matrix,
        )


@router.post(
    "/permission-sets/{set_id}/clone", status_code=201, dependencies=[Depends(require_not_client)]
)
async def clone_permission_set(
    set_id: uuid.UUID,
    body: CloneRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).clone_set(set_id, body.name)


@router.patch("/permission-sets/{set_id}", dependencies=[Depends(require_not_client)])
async def update_permission_set(
    set_id: uuid.UUID,
    body: PermissionSetUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).update_set(
            set_id,
            fields=body.model_fields_set,
            name=body.name,
            description=body.description,
            role_kind=body.role_kind,
            matrix=body.matrix,
        )


@router.delete(
    "/permission-sets/{set_id}", status_code=204, dependencies=[Depends(require_not_client)]
)
async def delete_permission_set(
    set_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    _require_admin(org)
    with http_errors():
        await permissions_app(bind_scope(db, org)).delete_set(set_id)


@router.post("/permission-sets/{set_id}/reset", dependencies=[Depends(require_not_client)])
async def reset_permission_set(
    set_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).reset_set(set_id)


@router.patch("/members/{member_user_id}/permissions", dependencies=[Depends(require_not_client)])
async def update_member_permissions(
    member_user_id: uuid.UUID,
    body: MemberPermissionUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).update_member(
            member_user_id,
            fields=body.model_fields_set,
            permission_set_id=body.permission_set_id,
            assigned_data_only=body.assigned_data_only,
            is_client=body.is_client,
        )


@router.get("/members/{member_user_id}/permissions", dependencies=[Depends(require_not_client)])
async def get_member_permissions(
    member_user_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).get_member(member_user_id)


@router.post("/impersonate")
async def start_impersonation(
    body: ImpersonateRequest,
    user: CurrentUser = Depends(get_current_user),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).start_impersonation(
            target_org_id=body.org_id, target_user_id=body.user_id
        )


@router.get("/impersonatable-users")
async def list_impersonatable_users(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).impersonatable_users()


@router.get("/audit-log")
async def list_audit_log(
    action: str | None = None,
    actor: str | None = None,
    target_type: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).list_audit(
            action=action,
            actor=actor,
            target_type=target_type,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )


@router.get("/audit-log/facets")
async def audit_log_facets(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    _require_admin(org)
    with http_errors():
        return await permissions_app(bind_scope(db, org)).audit_facets()


@router.get("/audit-log/export")
async def export_audit_log(
    action: str | None = None,
    actor: str | None = None,
    target_type: str | None = None,
    since: str | None = None,
    until: str | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Response:
    _require_admin(org)
    with http_errors():
        content = await permissions_app(bind_scope(db, org)).export_audit(
            action=action, actor=actor, target_type=target_type, since=since, until=until
        )
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit-log.csv"},
    )


enforce_module(router, "settings", exempt_paths=("/me", "/me/prefs"))
