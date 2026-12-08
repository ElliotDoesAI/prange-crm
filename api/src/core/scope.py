from __future__ import annotations
import uuid
from dataclasses import dataclass
from typing import Any
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.principals import AdapterGrant, adapter_actor


@dataclass(frozen=True, slots=True)
class Viewer:
    user_id: uuid.UUID
    assignment_user_id: uuid.UUID
    role: str
    assigned_data_only: bool
    actor: str
    impersonating: bool
    is_client: bool = False

    @classmethod
    def of(cls, org: Any, *, actor: str | None = None) -> "Viewer":
        evidence = getattr(org, "membership_evidence", None)
        if isinstance(evidence, AdapterGrant):
            adapter = evidence.adapter
            adapter_id = adapter.id
            audit_id = getattr(org, "audit_actor_id", None) or adapter_id
            return cls(
                user_id=audit_id,
                assignment_user_id=adapter_id,
                role="service_adapter",
                assigned_data_only=False,
                actor=actor if actor is not None else adapter_actor(adapter),
                impersonating=False,
            )
        member = getattr(org, "member", None)
        if member is None:
            raise ValueError("cannot resolve a viewer without a membership")
        return cls(
            user_id=org.user.user_id,
            assignment_user_id=getattr(member, "user_id", None) or org.user.user_id,
            is_client=bool(getattr(member, "is_client", False)),
            role=getattr(member, "role", "") or "",
            assigned_data_only=bool(getattr(member, "assigned_data_only", False)),
            actor=actor if actor is not None else str(org.user.user_id),
            impersonating=bool(getattr(org, "impersonating", False)),
        )

    @property
    def restricts_assigned_data(self) -> bool:
        return self.assigned_data_only and self.role not in ADMIN_MEMBER_ROLES

    def can_see(self, assigned_to: uuid.UUID | None) -> bool:
        return not self.restricts_assigned_data or assigned_to == self.assignment_user_id


@dataclass(frozen=True, slots=True)
class Scope:
    db: AsyncSession
    organization: Any
    viewer: Viewer

    @classmethod
    def bind(cls, db: AsyncSession, org: Any, *, actor: str) -> "Scope":
        return cls(db=db, organization=org.org, viewer=Viewer.of(org, actor=actor))

    @property
    def organization_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def user_id(self) -> uuid.UUID:
        return self.viewer.user_id

    @property
    def actor(self) -> str:
        return self.viewer.actor

    @property
    def impersonating(self) -> bool:
        return self.viewer.impersonating

    def select(self, model: Any) -> Select:
        org_id = getattr(model, "org_id", None)
        if org_id is None:
            raise TypeError(f"{model!r} does not expose org_id")
        statement = select(model).where(org_id == self.organization_id)
        return self.restrict(statement, model)

    def restrict(self, statement: Select, model: Any) -> Select:
        assigned_to = getattr(model, "assigned_to", None)
        if self.viewer.restricts_assigned_data and assigned_to is not None:
            statement = statement.where(assigned_to == self.viewer.assignment_user_id)
        return statement

    def can_see(self, assigned_to: uuid.UUID | None) -> bool:
        return self.viewer.can_see(assigned_to)
