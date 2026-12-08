from __future__ import annotations
import logging
import time
import uuid
from fastapi import Depends, HTTPException, status
from fastapi.routing import APIRoute
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.organization import OrgMember
from src.core.models.permissions import (
    ADMIN_MEMBER_ROLES,
    DEFAULT_SETS,
    MODULES,
    AuditLog,
    PermissionSet,
    build_default_matrix,
    factory_matrix_for_set,
)
from src.core.principals import AdapterGrant
from src.core.scope import Viewer

logger = logging.getLogger(__name__)
IMPERSONATION_TTL = 60 * 60
CRM_GATE_ATTR = "crm_gate"


def _mark_gate(obj, marker: dict):
    setattr(obj, CRM_GATE_ATTR, marker)
    return obj


def _effective_matrix(member: OrgMember, perm_set: PermissionSet | None) -> dict:
    if member.role in ADMIN_MEMBER_ROLES:
        return {m: {"enabled": True, "view": True, "edit": True} for m in MODULES}
    if perm_set is None:
        return {m: {"enabled": False, "view": False, "edit": False} for m in MODULES}
    assigned = perm_set.matrix or {}
    factory = factory_matrix_for_set(name=perm_set.name, role_kind=perm_set.role_kind)
    _deny = {"enabled": False, "view": False, "edit": False}
    return {m: assigned[m] if m in assigned else factory.get(m, _deny) for m in MODULES}


def matrix_allows(matrix: dict, module: str, action: str) -> bool:
    cell = matrix.get(module)
    if not cell:
        return False
    if not cell.get("enabled", False):
        return False
    if action == "view":
        return bool(cell.get("view", False))
    if action == "edit":
        return bool(cell.get("edit", False))
    return False


async def _load_member_perm_set(db: AsyncSession, member: OrgMember) -> PermissionSet | None:
    if member.permission_set_id is None:
        return None
    return (
        await db.execute(select(PermissionSet).where(PermissionSet.id == member.permission_set_id))
    ).scalar_one_or_none()


def require(module: str, action: str = "view", *, org_dependency=get_current_org):
    if module not in MODULES:
        raise ValueError(f"unknown module {module!r}")
    if action not in ("view", "edit"):
        raise ValueError(f"unknown action {action!r}")

    async def _dep(
        org: OrgContext = Depends(org_dependency), db: AsyncSession = Depends(get_db)
    ) -> OrgContext:
        if isinstance(getattr(org, "membership_evidence", None), AdapterGrant):
            return org
        member = org.member
        if member is None:
            raise ValueError("cannot enforce a module without a membership")
        if member.role in ADMIN_MEMBER_ROLES:
            return org
        perm_set = await _load_member_perm_set(db, member)
        matrix = _effective_matrix(member, perm_set)
        if not matrix_allows(matrix, module, action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"permission denied: {module}.{action}",
            )
        return org

    _mark_gate(_dep, {"kind": "module", "module": module, "action": action})
    return _dep


_MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _dependant_resolves(dependant, target, _seen: set | None = None) -> bool:
    if _seen is None:
        _seen = set()
    for sub in dependant.dependencies:
        if sub.call is target:
            return True
        if id(sub) in _seen:
            continue
        _seen.add(id(sub))
        if _dependant_resolves(sub, target, _seen):
            return True
    return False


def route_is_org_scoped(route) -> bool:
    if not isinstance(route, APIRoute):
        return False
    dependant = getattr(route, "dependant", None)
    if dependant is None:
        return False
    return _dependant_resolves(
        dependant, get_current_org
    )


def _gate_depends(fn, marker: dict):
    _mark_gate(fn, marker)
    return Depends(fn)


def _declared_path(router, route: APIRoute) -> str:
    prefix = getattr(router, "prefix", "") or ""
    path = route.path
    if prefix and path.startswith(prefix):
        return path[len(prefix) :]
    return path


def enforce_module(
    router,
    module: str,
    *,
    overrides: dict[str, str] | None = None,
    exempt_paths: tuple[str, ...] = (),
    read_posts: "frozenset[str] | set[str] | tuple[str, ...] | list[str] | None" = None,
) -> None:
    if module not in MODULES:
        raise ValueError(f"unknown module {module!r}")
    overrides = overrides or {}
    read_posts = read_posts or ()
    for route in router.routes:
        if not route_is_org_scoped(route) or route.path in exempt_paths:
            continue
        org_dependency = get_current_org
        mod = module
        for suffix, override_mod in overrides.items():
            if route.path.endswith(suffix):
                mod = override_mod
                break
        action = "edit" if route.methods & _MUTATING_METHODS else "view"
        if action == "edit" and any((route.path.endswith(s) for s in read_posts)):
            action = "view"
        route.dependencies.append(
            _gate_depends(
                require(mod, action, org_dependency=org_dependency),
                {"kind": "module", "module": mod, "action": action},
            )
        )


async def require_not_client(org: OrgContext = Depends(get_current_org)) -> OrgContext:
    member = org.member
    if member is None:
        raise ValueError("cannot resolve a client gate without a membership")
    if member.is_client:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This action requires a workspace staff account.")
    return org


_mark_gate(require_not_client, {"kind": "client"})


def enforce_client_wall(
    router, *, allow: "frozenset[str] | set[str] | tuple[str, ...] | list[str] | None" = None
) -> None:
    allowed = frozenset(allow or ())
    marker = {"kind": "client"}
    for route in router.routes:
        if not route_is_org_scoped(route):
            continue
        if not route.methods & _MUTATING_METHODS:
            continue
        declared = _declared_path(router, route)
        if declared in allowed:
            continue
        route.dependencies.append(_gate_depends(require_not_client, marker))


def scope_assigned(stmt: Select, model, org: OrgContext) -> Select:
    viewer = Viewer.of(org)
    if not viewer.restricts_assigned_data:
        return stmt
    return stmt.where(model.assigned_to == viewer.assignment_user_id)


def can_see_row(assigned_to: uuid.UUID | None, org: OrgContext) -> bool:
    return Viewer.of(org).can_see(assigned_to)


async def ensure_default_sets(db: AsyncSession, org_id: uuid.UUID) -> list[PermissionSet]:
    existing = {
        ps.name: ps
        for ps in (await db.execute(select(PermissionSet).where(PermissionSet.org_id == org_id)))
        .scalars()
        .all()
    }
    created: list[PermissionSet] = []
    for name, role_kind, builder in DEFAULT_SETS:
        if name in existing:
            continue
        ps = PermissionSet(
            org_id=org_id,
            name=name,
            role_kind=role_kind,
            matrix=build_default_matrix(builder),
            is_system=True,
            description=f"Default {name} permission set",
        )
        db.add(ps)
        created.append(ps)
    if created:
        try:
            await db.flush()
        except IntegrityError:
            pass
    return list(existing.values()) + created


async def audit(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    action: str,
    impersonated: bool = False,
    target_type: str | None = None,
    target_id: str | None = None,
    meta: dict | None = None,
) -> AuditLog:
    row = AuditLog(
        org_id=org_id,
        actor_user_id=actor_user_id,
        impersonated=impersonated,
        action=action,
        target_type=target_type,
        target_id=target_id,
        meta=meta or {},
    )
    db.add(row)
    await db.flush()
    return row


def mint_impersonation_token(
    *,
    admin_user_id: uuid.UUID,
    target_org_id: uuid.UUID,
    secret: str,
    target_user_id: uuid.UUID | None = None,
) -> str:
    import hashlib
    import hmac

    exp = int(time.time()) + IMPERSONATION_TTL
    if target_user_id is not None:
        payload = f"{admin_user_id}:{target_org_id}:{exp}:{target_user_id}"
    else:
        payload = f"{admin_user_id}:{target_org_id}:{exp}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def verify_impersonation_token(
    token: str, secret: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]:
    import hashlib
    import hmac

    parts = token.split(":")
    if len(parts) == 4:
        admin_s, org_s, exp_s, sig = parts
        target_user_s: str | None = None
        payload = f"{admin_s}:{org_s}:{exp_s}"
    elif len(parts) == 5:
        admin_s, org_s, exp_s, target_user_s, sig = parts
        payload = f"{admin_s}:{org_s}:{exp_s}:{target_user_s}"
    else:
        raise HTTPException(status_code=400, detail="malformed impersonation token")
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=401, detail="bad impersonation signature")
    try:
        if int(exp_s) < int(time.time()):
            raise HTTPException(status_code=401, detail="impersonation token expired")
        target_user = uuid.UUID(target_user_s) if target_user_s else None
        return (uuid.UUID(admin_s), uuid.UUID(org_s), target_user)
    except ValueError:
        raise HTTPException(status_code=400, detail="malformed impersonation token")
