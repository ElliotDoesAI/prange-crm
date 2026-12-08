import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

MODULES: tuple[str, ...] = (
    "contacts",
    "conversations",
    "opportunities",
    "calendar",
    "attribution",
    "automations",
    "billing",
    "settings",
    "ads_media",
    "reporting",
    "snapshots",
    "agents",
    "proposals",
    "tasks",
)
ROLE_KINDS: tuple[str, ...] = (
    "agency_admin",
    "agency_user",
    "account_admin",
    "account_user",
    "client",
)
ADMIN_MEMBER_ROLES: frozenset[str] = frozenset({"owner", "admin"})


def _all(view: bool = True, edit: bool = True, enabled: bool = True) -> dict:
    return {"enabled": enabled, "view": view, "edit": edit}


def full_matrix() -> dict[str, dict]:
    return {m: _all() for m in MODULES}


def standard_matrix() -> dict[str, dict]:
    edit_modules = {
        "contacts",
        "conversations",
        "opportunities",
        "calendar",
        "proposals",
        "reporting",
        "tasks",
    }
    view_only = {"attribution", "automations", "agents"}
    matrix: dict[str, dict] = {}
    for m in MODULES:
        if m in edit_modules:
            matrix[m] = _all(view=True, edit=True)
        elif m in view_only:
            matrix[m] = _all(view=True, edit=False)
        else:
            matrix[m] = _all(view=False, edit=False, enabled=False)
    return matrix


def client_matrix() -> dict[str, dict]:
    visible = {"contacts", "conversations", "opportunities", "calendar", "reporting"}
    matrix: dict[str, dict] = {}
    for m in MODULES:
        if m in visible:
            matrix[m] = _all(view=True, edit=True)
        else:
            matrix[m] = _all(view=False, edit=False, enabled=False)
    return matrix


DEFAULT_SETS: tuple[tuple[str, str, str], ...] = (
    ("Admin", "account_admin", "full"),
    ("Standard User", "account_user", "standard"),
    ("Client", "client", "client"),
)
_MATRIX_BUILDERS = {"full": full_matrix, "standard": standard_matrix, "client": client_matrix}


def build_default_matrix(kind: str) -> dict[str, dict]:
    return _MATRIX_BUILDERS.get(kind, full_matrix)()


def factory_set_for(
    *, name: str | None = None, role_kind: str | None = None
) -> tuple[str, str, dict[str, dict]] | None:
    for n, rk, builder in DEFAULT_SETS:
        if name is not None and n == name:
            return (n, rk, build_default_matrix(builder))
    for n, rk, builder in DEFAULT_SETS:
        if role_kind is not None and rk == role_kind:
            return (n, rk, build_default_matrix(builder))
    return None


def factory_matrix_for_set(
    *, name: str | None = None, role_kind: str | None = None
) -> dict[str, dict]:
    resolved = factory_set_for(name=name, role_kind=role_kind)
    if resolved is not None:
        return resolved[2]
    return standard_matrix()


class PermissionSet(Base):
    __tablename__ = "permission_sets"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_crm_permission_sets_org_name"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    role_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="account_user")
    matrix: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_crm_audit_log_org_created", "org_id", "created_at"),
        Index("ix_crm_audit_log_actor", "actor_user_id", "created_at"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    impersonated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
