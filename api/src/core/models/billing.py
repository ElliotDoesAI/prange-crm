import uuid
from datetime import date, datetime
from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base


class BillingProfile(Base):
    __tablename__ = "billing_profiles"
    __table_args__ = (
        UniqueConstraint("org_id", name="uq_crm_billing_profile_org"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    plan: Mapped[dict | None] = mapped_column(JSONB, nullable=True, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class UsageRollup(Base):
    __tablename__ = "usage_rollups"
    __table_args__ = (
        UniqueConstraint("org_id", "day", "metric", name="uq_crm_usage_rollup_org_day_metric"),
        Index("ix_crm_usage_rollup_org_day", "org_id", "day"),
        Index("ix_crm_usage_rollup_unreported", "org_id", "stripe_reported_at"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    metric: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    stripe_reported_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    report_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_delta: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class LeadCharge(Base):
    __tablename__ = "lead_charges"
    __table_args__ = (
        UniqueConstraint("org_id", "contact_id", name="uq_crm_lead_charge_contact"),
        Index("ix_crm_lead_charge_org_status", "org_id", "status"),
        Index("ix_crm_lead_charge_org_captured", "org_id", "captured_at"),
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
    rate_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    channel: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    qualified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    qualify_reason: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="would_charge")
    stripe_invoice_item_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    charged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


WEBHOOK_EVENT_APPLIED = "applied"
WEBHOOK_EVENT_UNRESOLVED = "unresolved"


class BillingWebhookEvent(Base):
    __tablename__ = "billing_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "provider", "stripe_event_id", name="uq_crm_billing_webhook_events_provider_event"
        ),
        Index("ix_crm_billing_webhook_events_received_at", "received_at"),
        Index(
            "ix_crm_billing_webhook_events_unresolved",
            "received_at",
            postgresql_where=text("resolution_status = 'unresolved'"),
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="stripe")
    stripe_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(160), nullable=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="SET NULL"), nullable=True
    )
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    connected_account: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolution_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=WEBHOOK_EVENT_UNRESOLVED
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Wallet(Base):
    __tablename__ = "wallets"
    __table_args__ = (
        UniqueConstraint("org_id", name="uq_crm_wallets_org"),
        UniqueConstraint("org_id", "id", name="uq_crm_wallets_org_id"),
        CheckConstraint("balance_cents >= 0", name="ck_crm_wallets_balance_nonneg"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="CASCADE"), nullable=False
    )
    balance_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    wallet_opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default=text("'usd'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WalletLedgerEntry(Base):
    __tablename__ = "wallet_ledger"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_wallet_ledger_org_id"),
        UniqueConstraint("org_id", "idempotency_key", name="uq_crm_wallet_ledger_idem"),
        ForeignKeyConstraint(
            ["org_id", "wallet_id"],
            ["crm.wallets.org_id", "crm.wallets.id"],
            name="fk_crm_wallet_ledger_wallet",
        ),
        CheckConstraint(
            "kind IN ('credit', 'debit', 'adjustment')", name="ck_crm_wallet_ledger_kind"
        ),
        CheckConstraint(
            "(kind = 'credit' AND amount_cents > 0) OR (kind = 'debit' AND amount_cents < 0) OR (kind = 'adjustment' AND amount_cents <> 0) OR (kind = 'adjustment' AND amount_cents = 0 AND source_kind = 'topup_intent' AND requested_amount_cents > 0)",
            name="ck_crm_wallet_ledger_amount",
        ),
        Index("ix_crm_wallet_ledger_history", "org_id", "wallet_id", text("created_at DESC")),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="CASCADE"), nullable=False
    )
    wallet_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    requested_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source_kind: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
