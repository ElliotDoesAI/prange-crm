import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

FORM_DEF_STATUSES = ("active", "retired")


class IntakeFormDef(Base):
    __tablename__ = "intake_form_defs"
    __table_args__ = (
        UniqueConstraint("org_id", "version", name="uq_crm_intake_form_defs_org_version"),
        Index(
            "uq_crm_intake_form_defs_org_active",
            "org_id",
            unique=True,
            postgresql_where=sa_text("status = 'active'"),
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    questions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
