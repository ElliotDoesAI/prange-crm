import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

PROPOSAL_STATUSES = ("draft", "sent", "viewed", "signed", "declined")


class Proposal(Base):
    __tablename__ = "proposals"
    __table_args__ = (
        Index("ix_crm_proposals_org", "org_id"),
        Index("ix_crm_proposals_contact", "org_id", "contact_id"),
        Index("ix_crm_proposals_submission", "docuseal_submission_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.contacts.id", ondelete="CASCADE"), nullable=False
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.opportunities.id", ondelete="SET NULL"), nullable=True
    )
    docuseal_template_id: Mapped[int | None] = mapped_column(nullable=True)
    docuseal_submission_id: Mapped[int | None] = mapped_column(nullable=True)
    docuseal_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    urls: Mapped[dict | None] = mapped_column(JSONB, nullable=True, default=dict)
    pricing: Mapped[dict | None] = mapped_column(JSONB, nullable=True, default=dict)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
