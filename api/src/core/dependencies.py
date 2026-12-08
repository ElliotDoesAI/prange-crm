import uuid
from dataclasses import dataclass
from typing import Any
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db, bind_named_system
from src.core.models.organization import Organization, OrgMember

security = HTTPBearer()


@dataclass
class CurrentUser:
    user_id: uuid.UUID
    email: str | None = None


@dataclass
class OrgContext:
    user: CurrentUser
    org: Organization
    member: OrgMember | None = None
    impersonating: bool = False
    membership_evidence: Any = None

    def __post_init__(self) -> None:
        from src.core.principals import HumanGrant

        if self.membership_evidence is None and self.member is not None:
            self.membership_evidence = HumanGrant(member=self.member)
        elif isinstance(self.membership_evidence, HumanGrant) and self.member is None:
            self.member = self.membership_evidence.member

    @property
    def principal_kind(self) -> str:
        from src.core.principals import AdapterGrant

        if isinstance(self.membership_evidence, AdapterGrant):
            return "service_adapter"
        return "human"

    @property
    def principal_id(self) -> uuid.UUID:
        from src.core.principals import AdapterGrant

        if isinstance(self.membership_evidence, AdapterGrant):
            return self.membership_evidence.adapter.id
        return self.user.user_id

    @property
    def audit_actor_id(self) -> uuid.UUID:
        return self.user.user_id

    @property
    def envelope(self):
        from src.core.principals import ActorEnvelope, PrincipalKind, human_envelope

        if self.principal_kind == "service_adapter":
            adapter = self.membership_evidence.adapter
            return ActorEnvelope(
                principal_kind=PrincipalKind.service_adapter,
                principal_id=adapter.id,
                acting_org=self.org,
                audit_actor_id=adapter.id,
                membership_evidence=self.membership_evidence,
                impersonating=False,
            )
        return human_envelope(
            user=self.user, org=self.org, member=self.member, impersonating=self.impersonating
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> CurrentUser:
    from src.core import mfa as mfa_gate

    authorized = await mfa_gate.authorize_token(
        credentials.credentials, settings.supabase_jwt_secret
    )
    return CurrentUser(user_id=authorized.user_id, email=authorized.email)


async def _lookup_existing_org(user: CurrentUser, db: AsyncSession) -> OrgContext | None:
    from src.core.principals import _lookup_existing_org as _impl

    return await _impl(user, db)


async def _resolve_org_by_id(user: CurrentUser, org_id: uuid.UUID, db: AsyncSession) -> OrgContext:
    from src.core.principals import _resolve_org_by_id as _impl

    return await _impl(user, org_id, db)


async def _resolve_impersonation(user: CurrentUser, token: str, db: AsyncSession) -> OrgContext:
    from src.core.config import settings
    from src.core.permissions import verify_impersonation_token

    admin_user_id, target_org_id, target_user_id = verify_impersonation_token(
        token, settings.supabase_jwt_secret
    )
    if admin_user_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="impersonation token does not match the authenticated user",
        )
    org = (
        await db.execute(select(Organization).where(Organization.id == target_org_id))
    ).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=404, detail="impersonated org not found")
    from src.core.principals import refuse_deactivated

    refuse_deactivated(org)
    if target_user_id is not None:
        member = (
            await db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == org.id, OrgMember.user_id == target_user_id
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise HTTPException(
                status_code=404, detail="impersonated user is not a member of the target org"
            )
        return OrgContext(user=user, org=org, member=member, impersonating=True)
    synthetic = OrgMember(
        org_id=org.id, user_id=user.user_id, role="member", is_client=True, assigned_data_only=False
    )
    return OrgContext(user=user, org=org, member=synthetic, impersonating=True)


async def get_current_org(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
    x_impersonate_token: str | None = Header(default=None, alias="X-Impersonate-Token"),
) -> OrgContext:
    from src.core.principals import resolve_current_org_context

    return await resolve_current_org_context(user, db, x_org_id, x_impersonate_token)


async def get_db_user_scoped(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AsyncSession:
    await bind_named_system(db, "team.membership")
    return db


async def _resolve_current_org(
    user: CurrentUser, db: AsyncSession, x_org_id: str | None, x_impersonate_token: str | None
) -> OrgContext:
    from src.core.principals import _resolve_current_org as _impl

    return await _impl(user, db, x_org_id, x_impersonate_token)
