from __future__ import annotations
import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.organization import Organization, OrgMember
from src.core.models.permissions import (
    ADMIN_MEMBER_ROLES,
    MODULES,
    ROLE_KINDS,
    AuditLog,
    PermissionSet,
    factory_set_for,
)
from src.core.models.user_prefs import UserPref
from src.core.permissions import audit, ensure_default_sets, mint_impersonation_token
from src.core.scope import Scope
from src.services._errors import BadRequest, Conflict, Forbidden, InvalidInput, NotFound

_ADMIN_ROLES = ADMIN_MEMBER_ROLES


def serialize_set(ps: PermissionSet) -> dict[str, Any]:
    stored = ps.matrix or {}
    matrix = {key: stored[key] for key in MODULES if key in stored}
    return {
        "id": str(ps.id),
        "name": ps.name,
        "description": ps.description,
        "role_kind": ps.role_kind,
        "matrix": matrix,
        "is_system": ps.is_system,
        "created_at": ps.created_at.isoformat() if ps.created_at else None,
        "updated_at": ps.updated_at.isoformat() if ps.updated_at else None,
    }


def validate_matrix(matrix: dict[str, Any]) -> dict[str, dict[str, bool]]:
    out: dict[str, dict[str, bool]] = {}
    for module, cell in matrix.items():
        if module not in MODULES:
            raise InvalidInput(f"unknown module: {module}")
        out[module] = {"enabled": cell.enabled, "view": cell.view, "edit": cell.edit}
    return out


class UserPrefWorkflows:
    def __init__(self, db: AsyncSession, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    async def get(self) -> dict[str, Any]:
        row = (
            await self.db.execute(select(UserPref).where(UserPref.user_id == self.user_id))
        ).scalar_one_or_none()
        return {"prefs": row.prefs if row is not None else {}}

    async def put(self, prefs: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(prefs, dict):
            raise InvalidInput("prefs must be a JSON object")
        stmt = (
            pg_insert(UserPref)
            .values(user_id=self.user_id, prefs=prefs)
            .on_conflict_do_update(
                index_elements=[UserPref.user_id], set_={"prefs": prefs, "updated_at": func.now()}
            )
        )
        await self.db.execute(stmt)
        await self.db.flush()
        row = (
            await self.db.execute(select(UserPref).where(UserPref.user_id == self.user_id))
        ).scalar_one()
        await self.db.refresh(row)
        return {"prefs": row.prefs}


class PermissionWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def whoami(self, email: str | None) -> dict[str, Any]:
        member = await self._current_member()
        perm_set = None
        if member.permission_set_id is not None:
            perm_set = (
                await self.db.execute(
                    select(PermissionSet).where(PermissionSet.id == member.permission_set_id)
                )
            ).scalar_one_or_none()
        return {
            "user_id": str(self.scope.user_id),
            "email": email,
            "org_id": str(self.scope.organization_id),
            "org_name": self.scope.organization.name,
            "org_type": self.scope.organization.org_type,
            "role": member.role,
            "is_client": member.is_client,
            "is_agency_admin": member.role in _ADMIN_ROLES and (not member.is_client),
            "assigned_data_only": member.assigned_data_only,
            "permission_set": serialize_set(perm_set) if perm_set else None,
            "modules": list(MODULES),
            "client_window": (self.scope.organization.settings or {}).get("client_window"),
        }

    async def _current_member(self) -> OrgMember:
        member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == self.scope.organization_id,
                    OrgMember.user_id == self.scope.viewer.assignment_user_id,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise NotFound("member not found")
        return member

    async def list_sets(self) -> list[dict[str, Any]]:
        await ensure_default_sets(self.db, self.scope.organization_id)
        rows = (
            (
                await self.db.execute(
                    select(PermissionSet)
                    .where(PermissionSet.org_id == self.scope.organization_id)
                    .order_by(PermissionSet.is_system.desc(), PermissionSet.name)
                )
            )
            .scalars()
            .all()
        )
        return [serialize_set(ps) for ps in rows]

    async def create_set(
        self, *, name: str, description: str | None, role_kind: str, matrix: dict[str, Any]
    ) -> dict[str, Any]:
        if role_kind not in ROLE_KINDS:
            raise InvalidInput(f"unknown role_kind: {role_kind}")
        ps = PermissionSet(
            org_id=self.scope.organization_id,
            name=name,
            description=description,
            role_kind=role_kind,
            matrix=validate_matrix(matrix),
            is_system=False,
        )
        self.db.add(ps)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("permission set name already exists") from exc
        return serialize_set(ps)

    async def _get_set(self, set_id: uuid.UUID) -> PermissionSet:
        ps = (
            await self.db.execute(
                select(PermissionSet).where(
                    PermissionSet.id == set_id, PermissionSet.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if ps is None:
            raise NotFound("permission set not found")
        return ps

    async def clone_set(self, set_id: uuid.UUID, name: str) -> dict[str, Any]:
        src = await self._get_set(set_id)
        clone = PermissionSet(
            org_id=self.scope.organization_id,
            name=name,
            description=f"Cloned from {src.name}",
            role_kind=src.role_kind,
            matrix=dict(src.matrix or {}),
            is_system=False,
        )
        self.db.add(clone)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("permission set name already exists") from exc
        return serialize_set(clone)

    async def update_set(
        self,
        set_id: uuid.UUID,
        *,
        fields: set[str],
        name: str | None,
        description: str | None,
        role_kind: str | None,
        matrix: dict[str, Any] | None,
    ) -> dict[str, Any]:
        ps = await self._get_set(set_id)
        changed = sorted((f for f in ("name", "description", "role_kind", "matrix") if f in fields))
        if "name" in fields and name is not None:
            ps.name = name
        if "description" in fields:
            ps.description = description
        if "role_kind" in fields and role_kind is not None:
            if role_kind not in ROLE_KINDS:
                raise InvalidInput(f"unknown role_kind: {role_kind}")
            ps.role_kind = role_kind
        if "matrix" in fields and matrix is not None:
            ps.matrix = validate_matrix(matrix)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("permission set name already exists") from exc
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="permission_set_updated",
            impersonated=self.scope.impersonating,
            target_type="permission_set",
            target_id=str(ps.id),
            meta={"is_system": ps.is_system, "fields": changed},
        )
        await self.db.refresh(ps)
        return serialize_set(ps)

    async def delete_set(self, set_id: uuid.UUID) -> None:
        ps = await self._get_set(set_id)
        if ps.is_system:
            raise Conflict("cannot delete a system permission set")
        await self.db.delete(ps)
        await self.db.flush()

    async def reset_set(self, set_id: uuid.UUID) -> dict[str, Any]:
        ps = await self._get_set(set_id)
        if not ps.is_system:
            raise BadRequest("only system permission sets can be factory-reset")
        factory = factory_set_for(name=ps.name, role_kind=ps.role_kind)
        if factory is None:
            raise BadRequest("no factory source for this permission set")
        factory_name, factory_role_kind, factory_matrix = factory
        ps.name = factory_name
        ps.role_kind = factory_role_kind
        ps.description = f"Default {factory_name} permission set"
        ps.matrix = factory_matrix
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("permission set name already exists") from exc
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="permission_set_reset",
            impersonated=self.scope.impersonating,
            target_type="permission_set",
            target_id=str(ps.id),
            meta={"is_system": True, "factory_name": factory_name},
        )
        await self.db.refresh(ps)
        return serialize_set(ps)

    async def update_member(
        self,
        member_user_id: uuid.UUID,
        *,
        fields: set[str],
        permission_set_id: uuid.UUID | None,
        assigned_data_only: bool | None,
        is_client: bool | None,
    ) -> dict[str, Any]:
        member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == self.scope.organization_id,
                    OrgMember.user_id == member_user_id,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise NotFound("member not found")
        if "permission_set_id" in fields:
            if permission_set_id is not None:
                await self._get_set(permission_set_id)
            member.permission_set_id = permission_set_id
        if "assigned_data_only" in fields and assigned_data_only is not None:
            member.assigned_data_only = assigned_data_only
        if "is_client" in fields and is_client is not None:
            member.is_client = is_client
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="member_permissions_updated",
            target_type="org_member",
            target_id=str(member_user_id),
            meta={
                "permission_set_id": str(member.permission_set_id)
                if member.permission_set_id
                else None,
                "assigned_data_only": member.assigned_data_only,
                "is_client": member.is_client,
            },
        )
        return {
            "user_id": str(member.user_id),
            "role": member.role,
            "permission_set_id": str(member.permission_set_id)
            if member.permission_set_id
            else None,
            "assigned_data_only": member.assigned_data_only,
            "is_client": member.is_client,
        }

    async def get_member(self, member_user_id: uuid.UUID) -> dict[str, Any]:
        member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == self.scope.organization_id,
                    OrgMember.user_id == member_user_id,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise NotFound("member not found")
        perm_set = None
        if member.permission_set_id is not None:
            perm_set = (
                await self.db.execute(
                    select(PermissionSet).where(PermissionSet.id == member.permission_set_id)
                )
            ).scalar_one_or_none()
        return {
            "user_id": str(member.user_id),
            "org_id": str(self.scope.organization_id),
            "role": member.role,
            "is_client": member.is_client,
            "is_agency_admin": member.role in _ADMIN_ROLES and (not member.is_client),
            "assigned_data_only": member.assigned_data_only,
            "permission_set": serialize_set(perm_set) if perm_set else None,
            "modules": list(MODULES),
        }

    async def start_impersonation(
        self, *, target_org_id: uuid.UUID, target_user_id: uuid.UUID | None
    ) -> dict[str, Any]:
        target = (
            await self.db.execute(select(Organization).where(Organization.id == target_org_id))
        ).scalar_one_or_none()
        if target is None:
            raise NotFound("target org not found")
        if getattr(target, "deactivated_at", None) is not None:
            raise Forbidden("org_deactivated")
        if (
            target.id != self.scope.organization_id
            and target.parent_org_id != self.scope.organization_id
        ):
            raise Forbidden("can only impersonate your own subaccounts")
        target_user_name: str | None = None
        if target_user_id is not None:
            target_member = (
                await self.db.execute(
                    select(OrgMember).where(
                        OrgMember.org_id == target.id, OrgMember.user_id == target_user_id
                    )
                )
            ).scalar_one_or_none()
            if target_member is None:
                raise NotFound("user is not a member of the target org")
            identity = await user_identities(self.db, [target_user_id])
            ident = identity.get(target_user_id, {})
            target_user_name = ident.get("name") or ident.get("email")
        token = mint_impersonation_token(
            admin_user_id=self.scope.user_id,
            target_org_id=target.id,
            secret=settings.supabase_jwt_secret,
            target_user_id=target_user_id,
        )
        await audit(
            self.db,
            org_id=target.id,
            actor_user_id=self.scope.user_id,
            action="impersonation_started",
            impersonated=True,
            target_type="user" if target_user_id else "organization",
            target_id=str(target_user_id) if target_user_id else str(target.id),
            meta={
                "home_org_id": str(self.scope.organization_id),
                "target_org_id": str(target.id),
                "target_user_id": str(target_user_id) if target_user_id else None,
            },
        )
        return {
            "token": token,
            "target_org_id": str(target.id),
            "target_org_name": target.name,
            "target_user_id": str(target_user_id) if target_user_id else None,
            "target_user_name": target_user_name,
            "expires_in": 3600,
            "header": "X-Impersonate-Token",
        }

    async def impersonatable_users(self) -> list[dict[str, Any]]:
        scope_orgs = (
            (
                await self.db.execute(
                    select(Organization).where(
                        (Organization.id == self.scope.organization_id)
                        | (Organization.parent_org_id == self.scope.organization_id)
                    )
                )
            )
            .scalars()
            .all()
        )
        org_by_id = {org.id: org for org in scope_orgs}
        scope_ids = list(org_by_id.keys())
        members = (
            (
                await self.db.execute(
                    select(OrgMember)
                    .where(OrgMember.org_id.in_(scope_ids))
                    .order_by(OrgMember.created_at)
                )
            )
            .scalars()
            .all()
        )
        identities = await user_identities(self.db, list({m.user_id for m in members}))
        out: list[dict[str, Any]] = []
        for member in members:
            ident = identities.get(member.user_id, {})
            org = org_by_id.get(member.org_id)
            out.append(
                {
                    "user_id": str(member.user_id),
                    "org_id": str(member.org_id),
                    "org_name": org.name if org else "",
                    "is_own_org": member.org_id == self.scope.organization_id,
                    "role": member.role,
                    "is_client": member.is_client,
                    "email": ident.get("email"),
                    "name": ident.get("name") or ident.get("email") or "Unknown user",
                }
            )
        out.sort(key=lambda row: (not row["is_own_org"], (row["name"] or "").lower()))
        return out

    def _parse_dt(self, value: str | None, *, end: bool = False) -> datetime | None:
        if not value:
            return None
        try:
            if len(value) == 10:
                dt = datetime.fromisoformat(value)
                if end:
                    dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
                return dt.replace(tzinfo=timezone.utc)
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise InvalidInput(f"invalid date: {value}") from exc

    def _audit_filters(
        self,
        *,
        action: str | None,
        actor: str | None,
        target_type: str | None,
        since: str | None,
        until: str | None,
    ) -> list[Any]:
        clauses: list[Any] = [AuditLog.org_id == self.scope.organization_id]
        if action:
            clauses.append(AuditLog.action == action)
        if actor:
            try:
                clauses.append(AuditLog.actor_user_id == uuid.UUID(actor))
            except ValueError as exc:
                raise InvalidInput("invalid actor id") from exc
        if target_type:
            clauses.append(AuditLog.target_type == target_type)
        since_dt = self._parse_dt(since)
        if since_dt:
            clauses.append(AuditLog.created_at >= since_dt)
        until_dt = self._parse_dt(until, end=True)
        if until_dt:
            clauses.append(AuditLog.created_at <= until_dt)
        return clauses

    def _audit_row(self, row: AuditLog) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "actor_user_id": str(row.actor_user_id),
            "impersonated": row.impersonated,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "meta": row.meta or {},
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    async def list_audit(
        self,
        *,
        action: str | None,
        actor: str | None,
        target_type: str | None,
        since: str | None,
        until: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        clauses = self._audit_filters(
            action=action, actor=actor, target_type=target_type, since=since, until=until
        )
        total = (
            await self.db.execute(select(func.count()).select_from(AuditLog).where(*clauses))
        ).scalar_one()
        rows = (
            (
                await self.db.execute(
                    select(AuditLog)
                    .where(*clauses)
                    .order_by(AuditLog.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return {
            "items": [self._audit_row(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    async def audit_facets(self) -> dict[str, Any]:
        actions = (
            (
                await self.db.execute(
                    select(AuditLog.action)
                    .where(AuditLog.org_id == self.scope.organization_id)
                    .distinct()
                    .order_by(AuditLog.action)
                )
            )
            .scalars()
            .all()
        )
        actors = (
            (
                await self.db.execute(
                    select(AuditLog.actor_user_id)
                    .where(AuditLog.org_id == self.scope.organization_id)
                    .distinct()
                )
            )
            .scalars()
            .all()
        )
        return {"actions": list(actions), "actors": [str(actor) for actor in actors]}

    async def export_audit(
        self,
        *,
        action: str | None,
        actor: str | None,
        target_type: str | None,
        since: str | None,
        until: str | None,
    ) -> str:
        clauses = self._audit_filters(
            action=action, actor=actor, target_type=target_type, since=since, until=until
        )
        rows = (
            (
                await self.db.execute(
                    select(AuditLog)
                    .where(*clauses)
                    .order_by(AuditLog.created_at.desc())
                    .limit(10000)
                )
            )
            .scalars()
            .all()
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "created_at",
                "action",
                "actor_user_id",
                "impersonated",
                "target_type",
                "target_id",
                "meta",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row.created_at.isoformat() if row.created_at else "",
                    row.action,
                    str(row.actor_user_id),
                    "yes" if row.impersonated else "no",
                    row.target_type or "",
                    row.target_id or "",
                    str(row.meta or {}),
                ]
            )
        return buf.getvalue()


async def user_identities(
    db: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, str | None]]:
    if not user_ids:
        return {}
    rows = await db.execute(
        text(
            "select id, email, coalesce(raw_user_meta_data->>'full_name', raw_user_meta_data->>'name') as full_name from auth.users where id = ANY(:ids)"
        ),
        {"ids": user_ids},
    )
    out: dict[uuid.UUID, dict[str, str | None]] = {}
    for row in rows:
        name = row.full_name
        if not name and row.email:
            name = row.email.split("@")[0].replace(".", " ").title()
        out[row.id] = {"email": row.email, "name": name}
    return out
