from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

PO_STATUSES = ("ordered", "received", "void")


class JobLaborEntry(Base):
    __tablename__ = "job_labor_entries"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_job_labor_entries_org_id"),
        ForeignKeyConstraint(
            ["org_id", "job_id"], ["crm.jobs.org_id", "crm.jobs.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["org_id", "supersedes_id"],
            ["crm.job_labor_entries.org_id", "crm.job_labor_entries.id"],
        ),
        Index("ix_crm_job_labor_entries_job", "org_id", "job_id"),
        Index(
            "uq_crm_job_labor_entries_successor",
            "org_id",
            "supersedes_id",
            unique=True,
            postgresql_where=text("supersedes_id IS NOT NULL"),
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
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    worker_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JobMaterialEntry(Base):
    __tablename__ = "job_material_entries"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_job_material_entries_org_id"),
        ForeignKeyConstraint(
            ["org_id", "job_id"], ["crm.jobs.org_id", "crm.jobs.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["org_id", "price_book_item_id"],
            ["crm.price_book_items.org_id", "crm.price_book_items.id"],
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["org_id", "supersedes_id"],
            ["crm.job_material_entries.org_id", "crm.job_material_entries.id"],
        ),
        Index("ix_crm_job_material_entries_job", "org_id", "job_id"),
        Index(
            "uq_crm_job_material_entries_successor",
            "org_id",
            "supersedes_id",
            unique=True,
            postgresql_where=text("supersedes_id IS NOT NULL"),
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
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    price_book_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JobPurchaseOrder(Base):
    __tablename__ = "job_purchase_orders"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_job_purchase_orders_org_id"),
        ForeignKeyConstraint(
            ["org_id", "job_id"], ["crm.jobs.org_id", "crm.jobs.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["org_id", "supersedes_id"],
            ["crm.job_purchase_orders.org_id", "crm.job_purchase_orders.id"],
        ),
        Index("ix_crm_job_purchase_orders_job", "org_id", "job_id"),
        Index(
            "uq_crm_job_purchase_orders_successor",
            "org_id",
            "supersedes_id",
            unique=True,
            postgresql_where=text("supersedes_id IS NOT NULL"),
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
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vendor: Mapped[str] = mapped_column(Text, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
