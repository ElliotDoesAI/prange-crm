import uuid
from datetime import datetime
from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.crypto import EncryptedSecret
from src.core.models.base import Base


class ConnectorAccount(Base):
    __tablename__ = "connector_accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "provider", name="uq_crm_connector_org_provider"),
        UniqueConstraint("org_id", "id", name="uq_crm_connector_accounts_org_id"),
        Index("ix_crm_connector_org", "org_id"),
        Index("ix_crm_connector_accounts_provider_external", "provider", "external_account_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    external_account_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    access_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True)
    refresh_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True)
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ConnectorRevenue(Base):
    __tablename__ = "connector_revenue"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "source", "kind", "external_id", name="uq_crm_connector_revenue"
        ),
        Index("ix_crm_connector_revenue_org", "org_id", "occurred_at"),
        Index("ix_crm_connector_revenue_contact", "org_id", "contact_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="invoice")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.contacts.id", ondelete="SET NULL"), nullable=True
    )
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="usd")
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ConnectorWebhookEvent(Base):
    __tablename__ = "connector_webhook_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "account_id"],
            ["crm.connector_accounts.org_id", "crm.connector_accounts.id"],
            ondelete="SET NULL (account_id)",
            name="fk_crm_connector_webhook_event_account",
        ),
        Index("ix_crm_connector_webhook_events_org", "org_id", "created_at"),
        Index(
            "ux_crm_connector_webhook_event_org",
            "org_id",
            "provider",
            "provider_account_id",
            "topic",
            "item_id",
            "occurred_at",
            unique=True,
            postgresql_where=text("org_id IS NOT NULL"),
        ),
        Index(
            "ux_crm_connector_webhook_event_quarantine",
            "provider",
            "provider_account_id",
            "topic",
            "item_id",
            "occurred_at",
            unique=True,
            postgresql_where=text("org_id IS NULL"),
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="CASCADE"), nullable=True
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_account_id: Mapped[str] = mapped_column(
        String(255), nullable=False, server_default=text("''")
    )
    topic: Mapped[str] = mapped_column(String(60), nullable=False)
    item_id: Mapped[str] = mapped_column(String(255), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurred_at_sentineled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    payload_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    verification: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    resolution: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'legacy'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    lease_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retention_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("(now() + interval '30 days')")
    )
    minimized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConnectorSyncRun(Base):
    __tablename__ = "connector_sync_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "account_id"],
            ["crm.connector_accounts.org_id", "crm.connector_accounts.id"],
            ondelete="CASCADE",
            name="fk_crm_connector_sync_runs_account",
        ),
        Index(
            "ux_crm_connector_sync_runs_active",
            "org_id",
            "account_id",
            "kind",
            unique=True,
            postgresql_where=text("finished_at IS NULL"),
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'running'")
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    counters: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
