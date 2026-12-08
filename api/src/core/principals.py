from __future__ import annotations
import logging
import uuid
from dataclasses import dataclass
from typing import Any
from collections.abc import Awaitable, Callable
from fastapi import HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import clear_bypass_and_set_org, set_rls_org, bind_named_system
from src.core.dependencies import CurrentUser, OrgContext
from src.core.models.organization import Organization, OrgMember

logger = logging.getLogger(__name__)
DecodeUser = Callable[[HTTPAuthorizationCredentials], Awaitable[CurrentUser]]


def adapter_actor(adapter: Any) -> str:
    return f"api:{adapter.key}"


def refuse_deactivated(org: Organization) -> None:
    if getattr(org, "deactivated_at", None) is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="org_deactivated")


async def _lookup_existing_org(user: CurrentUser, db: AsyncSession) -> OrgContext | None:
    result = await db.execute(
        select(OrgMember, Organization)
        .join(Organization, Organization.id == OrgMember.org_id)
        .where(OrgMember.user_id == user.user_id, Organization.deactivated_at.is_(None))
    )
    memberships = [OrgContext(user=user, org=org, member=member) for member, org in result.all()]
    if not memberships:
        return None
    if len(memberships) == 1:
        return memberships[0]
    memberships.sort(key=lambda m: (m.member.created_at, str(m.org.id)))
    selected = memberships[0]
    logger.info(
        "Resolved user %s to org %s out of %d memberships",
        user.user_id,
        selected.org.id,
        len(memberships),
    )
    return selected


async def _resolve_org_by_id(user: CurrentUser, org_id: uuid.UUID, db: AsyncSession) -> OrgContext:
    result = await db.execute(
        select(OrgMember, Organization)
        .join(Organization, Organization.id == OrgMember.org_id)
        .where(OrgMember.user_id == user.user_id, OrgMember.org_id == org_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="not a member of the requested org"
        )
    member, org = row
    refuse_deactivated(org)
    return OrgContext(user=user, org=org, member=member)


async def resolve_current_org_context(
    user: CurrentUser, db: AsyncSession, x_org_id: str | None, x_impersonate_token: str | None
) -> OrgContext:
    if x_impersonate_token:
        await bind_named_system(db, "auth.membership")
        from src.core.dependencies import _resolve_impersonation

        ctx = await _resolve_impersonation(user, x_impersonate_token, db)
        await clear_bypass_and_set_org(db, ctx.org.id)
        return ctx
    if x_org_id:
        try:
            target = uuid.UUID(x_org_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="X-Org-Id is not a valid UUID"
            )
        await set_rls_org(db, target)
        return await _resolve_org_by_id(user, target, db)
    await bind_named_system(db, "auth.membership")
    ctx = await _resolve_current_org(user, db, None, None)
    await clear_bypass_and_set_org(db, ctx.org.id)
    return ctx


async def _resolve_current_org(
    user: CurrentUser, db: AsyncSession, x_org_id: str | None, x_impersonate_token: str | None
) -> OrgContext:
    if x_impersonate_token:
        from src.core.dependencies import _resolve_impersonation

        return await _resolve_impersonation(user, x_impersonate_token, db)
    if x_org_id:
        try:
            target = uuid.UUID(x_org_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="X-Org-Id is not a valid UUID"
            )
        return await _resolve_org_by_id(user, target, db)
    existing = await _lookup_existing_org(user, db)
    if existing:
        return existing
    logger.info("org.resolve_denied user_id=%s reason=no_membership", user.user_id)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail="not a member of any organization"
    )


import enum
import uuid
from dataclasses import dataclass
from typing import Any
from src.core.models.organization import OrgMember


class PrincipalKind(str, enum.Enum):
    human = "human"
    service_adapter = "service_adapter"
    external = "external"


@dataclass(frozen=True, slots=True)
class HumanGrant:
    member: OrgMember

    def __post_init__(self) -> None:
        if self.member is None:
            raise ValueError("HumanGrant.member is required")


@dataclass(frozen=True, slots=True)
class AdapterGrant:
    adapter: object
    pinned_org_id: uuid.UUID


MembershipEvidence = HumanGrant | AdapterGrant


@dataclass(frozen=True, slots=True)
class ActorEnvelope:
    principal_kind: PrincipalKind
    principal_id: uuid.UUID
    acting_org: Any
    audit_actor_id: uuid.UUID
    membership_evidence: MembershipEvidence
    impersonating: bool = False

    def __post_init__(self) -> None:
        kind = self.principal_kind
        if kind is PrincipalKind.external or kind == PrincipalKind.external.value:
            raise ValueError("reserved principal_kind 'external' is uninhabited")
        if kind is PrincipalKind.human and (not isinstance(self.membership_evidence, HumanGrant)):
            raise ValueError("human envelope requires HumanGrant")
        if kind is PrincipalKind.service_adapter and (
            not isinstance(self.membership_evidence, AdapterGrant)
        ):
            raise ValueError("service_adapter envelope requires AdapterGrant")


def human_envelope(
    *, user: Any, org: Any, member: OrgMember, impersonating: bool = False
) -> ActorEnvelope:
    if member is None:
        raise ValueError("HumanGrant requires a membership")
    return ActorEnvelope(
        principal_kind=PrincipalKind.human,
        principal_id=user.user_id,
        acting_org=org,
        audit_actor_id=user.user_id,
        membership_evidence=HumanGrant(member=member),
        impersonating=bool(impersonating),
    )


KIND_HUMAN = "human"
KIND_SERVICE_ADAPTER = "service_adapter"
KIND_EXTERNAL = "external"


def _envelope_of(org_or_envelope: Any) -> Any:
    for name in ("envelope", "actor_envelope"):
        held = getattr(org_or_envelope, name, None)
        if held is not None:
            return held
    return org_or_envelope


def principal_kind_of(org_or_envelope: Any) -> str:
    envelope = _envelope_of(org_or_envelope)
    kind = getattr(envelope, "principal_kind", None)
    if kind is not None:
        value = getattr(kind, "value", kind)
        text = str(value)
        if text:
            return text
    return KIND_HUMAN


def audit_actor_id_of(org_or_envelope: Any) -> uuid.UUID:
    envelope = _envelope_of(org_or_envelope)
    value = getattr(envelope, "audit_actor_id", None)
    if value is None:
        user = getattr(org_or_envelope, "user", None)
        if user is None:
            user = getattr(envelope, "user", None)
        value = getattr(user, "user_id", None) if user is not None else None
    if value is None:
        raise ValueError("envelope has no audit_actor_id")
    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


def acting_org_id_of(org_or_envelope: Any) -> uuid.UUID:
    envelope = _envelope_of(org_or_envelope)
    acting = getattr(envelope, "acting_org", None)
    if acting is not None:
        oid = getattr(acting, "id", acting)
        return oid if isinstance(oid, uuid.UUID) else uuid.UUID(str(oid))
    org = getattr(org_or_envelope, "org", None)
    if org is None:
        org = getattr(envelope, "org", None)
    oid = getattr(org, "id", None) if org is not None else None
    if oid is None:
        raise ValueError("envelope has no acting org")
    return oid if isinstance(oid, uuid.UUID) else uuid.UUID(str(oid))


def _adapter_key_of(org_or_envelope: Any) -> str | None:
    if principal_kind_of(org_or_envelope) != KIND_SERVICE_ADAPTER:
        return None
    envelope = _envelope_of(org_or_envelope)
    evidence = getattr(envelope, "membership_evidence", None)
    adapter = getattr(evidence, "adapter", None) if evidence is not None else None
    if adapter is None:
        adapter = getattr(envelope, "adapter", None)
    key = getattr(adapter, "key", None) if adapter is not None else None
    if key:
        return str(key)
    return None


def record_actor_string(org_or_envelope: Any) -> str:
    from src.services import actor as actor_service

    key = _adapter_key_of(org_or_envelope)
    if key is not None:
        return actor_service.for_api(key)
    return actor_service.for_user(audit_actor_id_of(org_or_envelope))


def _impersonating_of(org_or_envelope: Any) -> bool:
    envelope = _envelope_of(org_or_envelope)
    return bool(
        getattr(envelope, "impersonating", False)
        or getattr(org_or_envelope, "impersonating", False)
    )


async def stamp_owned_audit(
    db: Any,
    org_or_envelope: Any,
    *,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    meta: dict | None = None,
) -> Any:
    from src.core.permissions import audit

    return await audit(
        db,
        org_id=acting_org_id_of(org_or_envelope),
        actor_user_id=audit_actor_id_of(org_or_envelope),
        action=action,
        impersonated=_impersonating_of(org_or_envelope),
        target_type=target_type,
        target_id=target_id,
        meta=meta,
    )
