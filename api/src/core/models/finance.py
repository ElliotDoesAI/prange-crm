import hashlib
import uuid
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import NamedTuple
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType
from src.core.models.base import Base

LEDGER_SOURCES = ("stripe_invoice", "stripe_fee", "bank_transaction", "manual")
ATTRIBUTION_SOURCES = ("manual", "attribution", "override")


class DefaultAccount(NamedTuple):
    code: str
    name: str
    account_class: str
    normal_balance: str
    category: str | None = None
    is_clearing: bool = False


def _nb(account_class: str) -> str:
    return "debit" if account_class in ("asset", "expense") else "credit"


DEFAULT_ACCOUNTS: tuple[DefaultAccount, ...] = (
    DefaultAccount("1000", "Clearing", "asset", _nb("asset"), is_clearing=True),
    DefaultAccount("2000", "Accounts Payable", "liability", _nb("liability")),
    DefaultAccount("3000", "Owner Equity", "equity", _nb("equity")),
    DefaultAccount("4000", "Revenue", "income", _nb("income"), category="revenue"),
    DefaultAccount("5000", "Domains", "expense", _nb("expense"), category="domains"),
    DefaultAccount("5010", "AI", "expense", _nb("expense"), category="ai"),
    DefaultAccount("5020", "Software", "expense", _nb("expense"), category="software"),
    DefaultAccount("5030", "Cost of Goods", "expense", _nb("expense"), category="cogs"),
    DefaultAccount("5040", "Infrastructure", "expense", _nb("expense"), category="infrastructure"),
    DefaultAccount("5050", "Ads", "expense", _nb("expense"), category="ads"),
    DefaultAccount("5060", "Fees", "expense", _nb("expense"), category="fees"),
    DefaultAccount("5070", "Contractors", "expense", _nb("expense"), category="contractors"),
    DefaultAccount("5080", "Education", "expense", _nb("expense"), category="education"),
    DefaultAccount("5090", "Equipment", "expense", _nb("expense"), category="equipment"),
    DefaultAccount("6000", "Meals", "expense", _nb("expense"), category="meals"),
    DefaultAccount("6010", "Payroll", "expense", _nb("expense"), category="payroll"),
    DefaultAccount("6020", "Stripe Fees", "expense", _nb("expense"), category="stripe_fees"),
    DefaultAccount("6999", "Uncategorized", "expense", _nb("expense"), category="uncategorized"),
)
VENDOR_CATEGORIES: tuple[str, ...] = (
    "domains",
    "ai",
    "software",
    "cogs",
    "infrastructure",
    "ads",
    "fees",
    "contractors",
    "education",
    "equipment",
    "meals",
    "payroll",
    "stripe_fees",
    "revenue",
)


def default_accounts_digest(rows: tuple[DefaultAccount, ...] | None = None) -> str:
    accounts = rows if rows is not None else DEFAULT_ACCOUNTS
    payload = "\n".join(
        (
            f"{a.code}\t{a.name}\t{a.account_class}\t{a.normal_balance}\ttrue"
            for a in sorted(accounts, key=lambda item: item.code)
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class StripeAccount(Base):
    __tablename__ = "stripe_accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "account_key", name="uq_crm_stripe_accounts"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    env_key_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_business_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StripeInvoice(Base):
    __tablename__ = "stripe_invoices"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "account_key", "stripe_invoice_id", name="uq_crm_stripe_invoices"
        ),
        Index("ix_crm_stripe_invoices_org_paid", "org_id", "paid_at"),
        Index("ix_crm_stripe_invoices_cust", "org_id", "stripe_customer_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    stripe_invoice_id: Mapped[str] = mapped_column(String(255), nullable=False)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    amount_due_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    amount_paid_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    subtotal_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    recurring_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    one_time_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(
        String(8), nullable=False, default="usd", server_default="usd"
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at_stripe: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    hosted_invoice_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    business_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    product_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    invoice_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StripeSubscription(Base):
    __tablename__ = "stripe_subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "account_key", "stripe_subscription_id", name="uq_crm_stripe_subscriptions"
        ),
        Index("ix_crm_stripe_subs_org_status", "org_id", "status"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    stripe_subscription_id: Mapped[str] = mapped_column(String(255), nullable=False)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    current_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    monthly_amount_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    business_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    product_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    subscription_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StripeBalanceTransaction(Base):
    __tablename__ = "stripe_balance_transactions"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "account_key", "stripe_balance_transaction_id", name="uq_crm_stripe_bal_txns"
        ),
        Index("ix_crm_stripe_bal_org_created", "org_id", "created_at_stripe"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    stripe_balance_transaction_id: Mapped[str] = mapped_column(String(255), nullable=False)
    txn_type: Mapped[str | None] = mapped_column("type", String(64), nullable=True)
    reporting_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    fee_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    net_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(
        String(8), nullable=False, default="usd", server_default="usd"
    )
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at_stripe: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FinanceProductBusinessUnitMap(Base):
    __tablename__ = "finance_product_business_unit_map"
    __table_args__ = (
        UniqueConstraint("org_id", "stripe_product_id", name="uq_crm_finance_product_bu"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stripe_product_id: Mapped[str] = mapped_column(String(255), nullable=False)
    business_unit: Mapped[str] = mapped_column(String(40), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FinanceLedger(Base):
    __tablename__ = "finance_ledger"
    __table_args__ = (
        UniqueConstraint("org_id", "source", "source_id", name="uq_crm_finance_ledger"),
        Index("ix_crm_finance_ledger_org_month", "org_id", "month"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[date_type] = mapped_column(Date, nullable=False)
    entry_date: Mapped[date_type] = mapped_column(Date, nullable=False)
    business_unit: Mapped[str] = mapped_column(
        String(40), nullable=False, default="internal_shared", server_default="internal_shared"
    )
    category: Mapped[str] = mapped_column(
        String(40), nullable=False, default="uncategorized", server_default="uncategorized"
    )
    subcategory: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vendor_or_customer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    revenue_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    expense_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)


class FinanceTransactionOverride(Base):
    __tablename__ = "finance_transaction_overrides"
    __table_args__ = (
        UniqueConstraint("org_id", "plaid_transaction_id", name="uq_crm_finance_txn_override"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    plaid_transaction_id: Mapped[str] = mapped_column(String(255), nullable=False)
    business_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    subcategory: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vendor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    include_in_pnl: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_transfer: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FinanceAcquisitionChannel(Base):
    __tablename__ = "finance_acquisition_channels"
    __table_args__ = (
        UniqueConstraint("org_id", "channel_key", name="uq_crm_finance_acq_channel"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_key: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default="100"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FinanceChannelSpend(Base):
    __tablename__ = "finance_channel_spend"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "month", "channel_key", "spend_label", name="uq_crm_finance_channel_spend"
        ),
        Index("ix_crm_finance_channel_spend_org_month", "org_id", "month"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    month: Mapped[date_type] = mapped_column(Date, nullable=False)
    channel_key: Mapped[str] = mapped_column(String(40), nullable=False)
    spend_label: Mapped[str] = mapped_column(
        String(160), nullable=False, default="", server_default=""
    )
    spend_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="manual", server_default="manual"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CustomerAcquisitionChannel(Base):
    __tablename__ = "customer_acquisition_channel"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "account_key", "stripe_customer_id", name="uq_crm_customer_acq_channel"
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
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    stripe_customer_id: Mapped[str] = mapped_column(String(255), nullable=False)
    channel_key: Mapped[str] = mapped_column(
        String(40), nullable=False, default="unknown", server_default="unknown"
    )
    attribution_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="manual", server_default="manual"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CustomerChannelOverride(Base):
    __tablename__ = "customer_channel_overrides"
    __table_args__ = (
        UniqueConstraint("org_id", "stripe_customer_id", name="uq_crm_customer_channel_override"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stripe_customer_id: Mapped[str] = mapped_column(String(255), nullable=False)
    account_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    channel_key: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PayrollCompOverride(Base):
    __tablename__ = "payroll_comp_overrides"
    __table_args__ = (
        UniqueConstraint(
            "org_id",
            "month",
            "account_key",
            "stripe_customer_id",
            "payee_key",
            name="uq_crm_payroll_comp_override",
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
    month: Mapped[date_type] = mapped_column(Date, nullable=False)
    account_key: Mapped[str] = mapped_column(String(64), nullable=False)
    stripe_customer_id: Mapped[str] = mapped_column(String(255), nullable=False)
    payee_key: Mapped[str] = mapped_column(
        String(64), nullable=False, default="scott", server_default="scott"
    )
    eligible: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    payout_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    one_time_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FinancePayrollAdjustment(Base):
    __tablename__ = "finance_payroll_adjustments"
    __table_args__ = (
        UniqueConstraint("org_id", "month", "payee_key", "label", name="uq_crm_payroll_adjustment"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    month: Mapped[date_type] = mapped_column(Date, nullable=False)
    payee_key: Mapped[str] = mapped_column(
        String(64), nullable=False, default="scott", server_default="scott"
    )
    label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    amount_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PGXid8(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "xid8"


class FinanceAccount(Base):
    __tablename__ = "finance_accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_finance_accounts_org_id"),
        UniqueConstraint("org_id", "code", name="uq_crm_finance_accounts_org_code"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_class: Mapped[str] = mapped_column(String(16), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(6), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FinanceJournalEntry(Base):
    __tablename__ = "finance_journal_entries"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_crm_finance_journal_entries_org_id"),
        ForeignKeyConstraint(
            ["org_id", "reverses_entry_id"],
            ["crm.finance_journal_entries.org_id", "crm.finance_journal_entries.id"],
        ),
        Index(
            "uq_crm_finance_journal_entries_reversal",
            "org_id",
            "reverses_entry_id",
            unique=True,
            postgresql_where=text("reverses_entry_id IS NOT NULL"),
        ),
        Index(
            "uq_crm_finance_journal_entries_source",
            "org_id",
            "source_kind",
            "source_ref",
            unique=True,
            postgresql_where=text("source_ref IS NOT NULL"),
        ),
        Index("ix_crm_finance_journal_entries_org_month", "org_id", "month"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entry_date: Mapped[date_type] = mapped_column(Date, nullable=False)
    month: Mapped[date_type] = mapped_column(Date, nullable=False)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_debit_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_credit_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reverses_entry_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_kind: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    posted_txid: Mapped[int] = mapped_column(
        PGXid8(), nullable=False, server_default=text("pg_current_xact_id()")
    )
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FinanceJournalLine(Base):
    __tablename__ = "finance_journal_lines"
    __table_args__ = (
        UniqueConstraint("org_id", "entry_id", "line_no", name="uq_crm_finance_journal_lines_no"),
        ForeignKeyConstraint(
            ["org_id", "entry_id"],
            ["crm.finance_journal_entries.org_id", "crm.finance_journal_entries.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["org_id", "account_id"],
            ["crm.finance_accounts.org_id", "crm.finance_accounts.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_crm_finance_journal_lines_account", "org_id", "account_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    debit_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    credit_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    business_unit: Mapped[str] = mapped_column(
        String(40), nullable=False, default="internal_shared", server_default="internal_shared"
    )
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
