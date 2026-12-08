import uuid
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

FORM_STATUSES = ("draft", "published", "archived")
FORM_SUBMISSION_STATUSES = ("ok", "disqualified", "duplicate", "spam")
FORM_FIELD_TYPES = (
    "text",
    "textarea",
    "email",
    "phone",
    "number",
    "select",
    "radio",
    "checkboxes",
    "date",
    "heading",
    "paragraph",
    "divider",
    "hidden",
    "consent",
)
FORM_LOGIC_OPS = ("equals", "not_equals", "contains", "empty", "not_empty", "gt", "lt", "checked")
FORM_LOGIC_ACTIONS = ("show", "hide", "disqualify", "redirect")
_DEFAULT_SCHEMA = {"steps": [{"id": "step_1", "fields": []}], "logic": []}


class Form(Base):
    __tablename__ = "forms"
    __table_args__ = (
        Index("ix_crm_forms_org", "org_id"),
        Index("ix_crm_forms_org_status", "org_id", "status"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    schema: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=lambda: dict(_DEFAULT_SCHEMA)
    )
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    view_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FormSubmission(Base):
    __tablename__ = "form_submissions"
    __table_args__ = (
        Index("ix_crm_form_submissions_form_created", "form_id", "created_at"),
        Index("ix_crm_form_submissions_org_created", "org_id", "created_at"),
        Index("ix_crm_form_submissions_contact", "contact_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    form_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.forms.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.contacts.id", ondelete="SET NULL"), nullable=True
    )
    data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    utm: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    page_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ok")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TriggerLink(Base):
    __tablename__ = "trigger_links"
    __table_args__ = (
        UniqueConstraint("org_id", "slug", name="uq_crm_trigger_links_org_slug"),
        Index("ix_crm_trigger_links_org", "org_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    code: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    destination_url: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TriggerLinkClick(Base):
    __tablename__ = "trigger_link_clicks"
    __table_args__ = (
        Index("ix_crm_trigger_link_clicks_link_created", "trigger_link_id", "created_at"),
        Index("ix_crm_trigger_link_clicks_org_created", "org_id", "created_at"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trigger_link_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.trigger_links.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
