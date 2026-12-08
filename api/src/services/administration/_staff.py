from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Tenant
from src.core.models.organization import OrgMember
from src.core.models.permissions import PermissionSet
from src.core.permissions import ensure_default_sets
from src.core.scope import Scope
from src.services._errors import BadGateway, Conflict, InvalidInput, NotFound, ServiceUnavailable

MUTATING_ROLES = {"owner", "admin"}
VALID_ROLES = {"owner", "admin", "member"}


class StaffWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(self) -> list[dict[str, Any]]:
        result = await self.db.execute(
            select(OrgMember)
            .where(OrgMember.org_id == self.scope.organization_id)
            .order_by(OrgMember.created_at.asc())
        )
        members = result.scalars().all()
        emails = await emails_for(self.db, [m.user_id for m in members])
        return [
            {
                "user_id": m.user_id,
                "email": emails.get(m.user_id),
                "role": m.role,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in members
        ]

    async def invite(
        self,
        *,
        email: str,
        role: str,
        is_client: bool,
        configured: bool,
        create_user: Any,
        mint_link: Any,
        deliver: Any,
        phone: str | None,
        org_name: str,
        redirect_to: str,
        login_url: str,
    ) -> dict[str, Any]:
        if role not in VALID_ROLES:
            raise InvalidInput(f"Invalid role '{role}'. Must be one of: {sorted(VALID_ROLES)}.")
        if not configured:
            raise ServiceUnavailable(
                "Staff invites are not configured (missing Supabase service-role key)."
            )
        user_id = await lookup_user_id(self.db, email)
        is_new = user_id is None
        if is_new:
            try:
                created = await create_user(email)
            except RuntimeError as exc:
                raise BadGateway("Failed to create the user in Supabase.") from exc
            user_id = created.get("id")
            if user_id is None:
                user_id = await lookup_user_id(self.db, email)
            if user_id is None:
                raise BadGateway("User was created but could not be resolved.")
            if isinstance(user_id, str):
                user_id = uuid.UUID(user_id)
        assert user_id is not None
        eff_role = role
        client_set_id: uuid.UUID | None = None
        if is_client:
            eff_role = "member"
            await ensure_default_sets(self.db, self.scope.organization_id)
            client_set_id = (
                await self.db.execute(
                    select(PermissionSet.id).where(
                        PermissionSet.org_id == self.scope.organization_id,
                        PermissionSet.name == "Client",
                    )
                )
            ).scalar_one_or_none()
        already_member = False
        existing = await get_member(self.db, self.scope.organization_id, user_id)
        if existing is not None:
            already_member = True
            if is_client and (not existing.is_client):
                existing.is_client = True
                if existing.role in MUTATING_ROLES:
                    existing.role = "member"
                if existing.permission_set_id is None and client_set_id is not None:
                    existing.permission_set_id = client_set_id
                await self.db.flush()
        else:
            member = OrgMember(
                org_id=self.scope.organization_id,
                user_id=user_id,
                role=eff_role,
                is_client=is_client,
                permission_set_id=client_set_id,
            )
            self.db.add(member)
            try:
                await self.db.flush()
            except IntegrityError:
                already_member = True
        if is_new:
            link = await mint_link(email, redirect_to)
            kind = "invite"
        else:
            link = login_url
            kind = "login"
        if link:
            delivery = await deliver(
                self.db,
                org_id=self.scope.organization_id,
                org_name=org_name,
                email=email,
                link=link,
                phone=phone,
                kind=kind,
            )
        else:
            delivery = {
                "email": False,
                "sms": False,
                "channels": [],
                "notes": ["link_generation_failed"],
            }
        returned_role = role if not already_member else existing.role if existing else role
        return {
            "status": "invited",
            "user_id": str(user_id),
            "role": returned_role,
            "is_new_user": is_new,
            "already_member": already_member,
            "link_sent": bool(link),
            "delivery": delivery,
        }

    async def update_role(self, user_id: uuid.UUID, role: str) -> dict[str, Any]:
        if role not in VALID_ROLES:
            raise InvalidInput(f"Invalid role '{role}'. Must be one of: {sorted(VALID_ROLES)}.")
        member = await get_member(self.db, self.scope.organization_id, user_id)
        if member is None:
            raise NotFound("User is not a member of this organization.")
        if member.role == "owner" and role != "owner":
            owners = await count_owners(self.db, self.scope.organization_id)
            if owners <= 1:
                raise Conflict("Cannot change the role of the last remaining owner.")
        member.role = role
        await self.db.flush()
        return {"status": "updated", "user_id": str(user_id), "role": member.role}

    async def remove(self, user_id: uuid.UUID) -> dict[str, Any]:
        member = await get_member(self.db, self.scope.organization_id, user_id)
        if member is None:
            raise NotFound("User is not a member of this organization.")
        if member.role == "owner":
            owners = await count_owners(self.db, self.scope.organization_id)
            if owners <= 1:
                raise Conflict("Cannot remove the last remaining owner.")
        await self.db.delete(member)
        await self.db.flush()
        return {"status": "removed", "user_id": str(user_id)}


async def emails_for(db: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    result = await db.execute(
        text("select id, email from auth.users where id = ANY(:ids)"), {"ids": user_ids}
    )
    return {row.id: row.email for row in result}


async def count_owners(db: AsyncSession, org_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(OrgMember)
        .where(OrgMember.org_id == org_id, OrgMember.role == "owner")
    )
    return int(result.scalar_one())


async def get_member(db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> OrgMember | None:
    result = await db.execute(
        select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def lookup_user_id(db: AsyncSession, email: str) -> uuid.UUID | None:
    result = await db.execute(
        text("select id from auth.users where lower(email) = lower(:email)"), {"email": email}
    )
    row = result.first()
    return row.id if row else None


async def tenant_sms_sender(db: AsyncSession, org_id: uuid.UUID) -> tuple[Any, Any] | None:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        return None
    return (tenant.sms_number or tenant.primary_number, tenant.location_id)
