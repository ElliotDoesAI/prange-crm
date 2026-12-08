"""Create the initial CRM schema, indexes and tenant policies."""

from alembic import op

revision = "001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE SCHEMA crm
""")
    op.execute("""
CREATE TABLE crm.organizations (
	id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	slug VARCHAR(255) NOT NULL, 
	org_type VARCHAR(16) DEFAULT 'client' NOT NULL, 
	parent_org_id UUID, 
	stripe_customer_id VARCHAR(255), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	settings JSONB, 
	custom_domain TEXT, 
	domain_status VARCHAR(16), 
	domain_token TEXT, 
	domain_verified_at TIMESTAMP WITH TIME ZONE, 
	domain_verified_by UUID, 
	deactivated_at TIMESTAMP WITH TIME ZONE, 
	deactivated_by UUID, 
	deactivation_reason TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (slug), 
	FOREIGN KEY(parent_org_id) REFERENCES crm.organizations (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_organizations_parent_org_id ON crm.organizations (parent_org_id)
""")
    op.execute("""
CREATE TABLE crm.principals (
	id UUID NOT NULL, 
	kind VARCHAR NOT NULL, 
	pinned_org_id UUID NOT NULL, 
	key VARCHAR NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_principals_key UNIQUE (key), 
	CONSTRAINT ck_crm_principals_kind CHECK (kind IN ('service_adapter', 'external'))
)
""")
    op.execute("""
CREATE TABLE crm.user_prefs (
	user_id UUID NOT NULL, 
	prefs JSONB DEFAULT '{}' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id)
)
""")
    op.execute("""
CREATE TABLE crm.ad_connections (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	provider VARCHAR(20) NOT NULL, 
	name VARCHAR(255), 
	ad_account_id VARCHAR(64), 
	page_id VARCHAR(64), 
	pixel_id VARCHAR(64), 
	instagram_id VARCHAR(64), 
	customer_id VARCHAR(32), 
	access_token TEXT, 
	status VARCHAR(20) NOT NULL, 
	config JSONB, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_connections_org ON crm.ad_connections (org_id, provider)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_connections_org_id ON crm.ad_connections (org_id)
""")
    op.execute("""
CREATE TABLE crm.ad_templates (
	id UUID NOT NULL, 
	org_id UUID, 
	name VARCHAR(255) NOT NULL, 
	vertical VARCHAR(80), 
	provider VARCHAR(20) NOT NULL, 
	description TEXT, 
	structure JSONB NOT NULL, 
	active BOOLEAN NOT NULL, 
	is_seed BOOLEAN NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_templates_org ON crm.ad_templates (org_id, provider)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_templates_org_id ON crm.ad_templates (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_templates_vertical ON crm.ad_templates (vertical)
""")
    op.execute("""
CREATE TABLE crm.agent_action_log (
	id UUID NOT NULL, 
	seq BIGINT GENERATED ALWAYS AS IDENTITY, 
	org_id UUID NOT NULL, 
	agent VARCHAR(80) NOT NULL, 
	action_type VARCHAR(64) NOT NULL, 
	target_type VARCHAR(40), 
	target_id UUID, 
	input JSONB NOT NULL, 
	reasoning TEXT, 
	tool_calls JSONB NOT NULL, 
	output JSONB NOT NULL, 
	risk VARCHAR(16) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	approval JSONB, 
	actor VARCHAR(80), 
	prev_hash TEXT, 
	hash TEXT, 
	content_ts TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_agentlog_org_seq ON crm.agent_action_log (org_id, seq)
""")
    op.execute("""
CREATE INDEX ix_crm_agentlog_target ON crm.agent_action_log (target_type, target_id)
""")
    op.execute("""
CREATE TABLE crm.agent_proposals (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	agent VARCHAR(80) NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	target_type VARCHAR(40), 
	target_id UUID, 
	title VARCHAR(240), 
	summary TEXT, 
	payload JSONB NOT NULL, 
	provenance JSONB NOT NULL, 
	version INTEGER DEFAULT '1' NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	target_snapshot JSONB, 
	status VARCHAR(20) NOT NULL, 
	risk VARCHAR(16) NOT NULL, 
	team_channel VARCHAR(64), 
	team_message_id UUID, 
	log_id UUID, 
	decided_by VARCHAR(80), 
	decided_at TIMESTAMP WITH TIME ZONE, 
	applied_result JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_agentprop_org_status ON crm.agent_proposals (org_id, status, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_agentprop_target ON crm.agent_proposals (target_type, target_id)
""")
    op.execute("""
CREATE TABLE crm.audit_log (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	actor_user_id UUID NOT NULL, 
	impersonated BOOLEAN NOT NULL, 
	action VARCHAR(80) NOT NULL, 
	target_type VARCHAR(60), 
	target_id VARCHAR(64), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_audit_log_actor ON crm.audit_log (actor_user_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_audit_log_org_created ON crm.audit_log (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_audit_log_org_id ON crm.audit_log (org_id)
""")
    op.execute("""
CREATE TABLE crm.bank_transactions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	item_id VARCHAR(255) NOT NULL, 
	plaid_transaction_id VARCHAR(255) NOT NULL, 
	account_id VARCHAR(255), 
	amount_cents BIGINT NOT NULL, 
	iso_currency VARCHAR(8), 
	name TEXT, 
	merchant_name VARCHAR(255), 
	category VARCHAR(128), 
	pending BOOLEAN DEFAULT 'false' NOT NULL, 
	date DATE, 
	raw JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_bank_transactions_txn UNIQUE (plaid_transaction_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_bank_transactions_item ON crm.bank_transactions (item_id)
""")
    op.execute("""
CREATE INDEX ix_crm_bank_transactions_org_date ON crm.bank_transactions (org_id, date)
""")
    op.execute("""
CREATE INDEX ix_crm_bank_transactions_org_id ON crm.bank_transactions (org_id)
""")
    op.execute("""
CREATE TABLE crm.billing_profiles (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	stripe_customer_id VARCHAR(255), 
	stripe_subscription_id VARCHAR(255), 
	plan JSONB, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_billing_profile_org UNIQUE (org_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_billing_profiles_org_id ON crm.billing_profiles (org_id)
""")
    op.execute("""
CREATE TABLE crm.billing_webhook_events (
	id UUID NOT NULL, 
	provider VARCHAR(32) NOT NULL, 
	stripe_event_id VARCHAR(255) NOT NULL, 
	event_type VARCHAR(160), 
	org_id UUID, 
	payload JSONB, 
	connected_account VARCHAR(255), 
	resolution_status VARCHAR(20) NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_billing_webhook_events_provider_event UNIQUE (provider, stripe_event_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_billing_webhook_events_received_at ON crm.billing_webhook_events (received_at)
""")
    op.execute("""
CREATE INDEX ix_crm_billing_webhook_events_unresolved ON crm.billing_webhook_events (received_at) WHERE resolution_status = 'unresolved'
""")
    op.execute("""
CREATE TABLE crm.calendars (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT, 
	slug VARCHAR(120) NOT NULL, 
	calendar_type VARCHAR(20) NOT NULL, 
	rr_strategy VARCHAR(24) NOT NULL, 
	auto_confirm BOOLEAN NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	widget_config JSONB, 
	confirmation_config JSONB, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_calendars_org_slug UNIQUE (org_id, slug), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_calendars_org ON crm.calendars (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_calendars_org_id ON crm.calendars (org_id)
""")
    op.execute("""
CREATE TABLE crm.connector_accounts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	provider VARCHAR(40) NOT NULL, 
	external_account_id VARCHAR(255), 
	access_token TEXT, 
	refresh_token TEXT, 
	scopes TEXT, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_connector_org_provider UNIQUE (org_id, provider), 
	CONSTRAINT uq_crm_connector_accounts_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_accounts_org_id ON crm.connector_accounts (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_accounts_provider_external ON crm.connector_accounts (provider, external_account_id)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_org ON crm.connector_accounts (org_id)
""")
    op.execute("""
CREATE TABLE crm.contacts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	first_name VARCHAR(255), 
	last_name VARCHAR(255), 
	phone VARCHAR(20), 
	email VARCHAR(320), 
	company VARCHAR(255), 
	source VARCHAR(50), 
	tags JSONB, 
	custom JSONB, 
	attribution JSONB, 
	acquisition_channel VARCHAR(20), 
	dnc BOOLEAN NOT NULL, 
	assigned_to UUID, 
	notes TEXT, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_contact_org_phone UNIQUE (org_id, phone), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_contacts_custom_gin ON crm.contacts USING gin (custom jsonb_path_ops)
""")
    op.execute("""
CREATE INDEX ix_crm_contacts_org_created ON crm.contacts (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_contacts_org_id ON crm.contacts (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_contacts_org_phone ON crm.contacts (org_id, phone)
""")
    op.execute("""
CREATE INDEX ix_crm_contacts_tags_gin ON crm.contacts USING gin (tags jsonb_path_ops)
""")
    op.execute("""
CREATE TABLE crm.custom_field_folders (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	parent_id UUID, 
	name VARCHAR(120) NOT NULL, 
	entity VARCHAR(20) NOT NULL, 
	position INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(parent_id) REFERENCES crm.custom_field_folders (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_custom_field_folders_org_id ON crm.custom_field_folders (org_id)
""")
    op.execute("""
CREATE TABLE crm.custom_objects (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(60) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	plural_name VARCHAR(120) NOT NULL, 
	description VARCHAR(500), 
	icon VARCHAR(60), 
	primary_field VARCHAR(60), 
	fields JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_custom_objects_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_custom_objects_org_id ON crm.custom_objects (org_id)
""")
    op.execute("""
CREATE TABLE crm.custom_values (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(100) NOT NULL, 
	value TEXT NOT NULL, 
	name VARCHAR(160), 
	folder VARCHAR(120), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_cv_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_custom_values_org_id ON crm.custom_values (org_id)
""")
    op.execute("""
CREATE TABLE crm.customer_acquisition_channel (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	stripe_customer_id VARCHAR(255) NOT NULL, 
	channel_key VARCHAR(40) DEFAULT 'unknown' NOT NULL, 
	attribution_source VARCHAR(64) DEFAULT 'manual' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_customer_acq_channel UNIQUE (org_id, account_key, stripe_customer_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_customer_acquisition_channel_org_id ON crm.customer_acquisition_channel (org_id)
""")
    op.execute("""
CREATE TABLE crm.customer_channel_overrides (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	stripe_customer_id VARCHAR(255) NOT NULL, 
	account_key VARCHAR(64), 
	channel_key VARCHAR(40) NOT NULL, 
	note TEXT, 
	reviewed_by VARCHAR(64), 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_customer_channel_override UNIQUE (org_id, stripe_customer_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_customer_channel_overrides_org_id ON crm.customer_channel_overrides (org_id)
""")
    op.execute("""
CREATE TABLE crm.device_tokens (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	expo_push_token VARCHAR(255) NOT NULL, 
	platform VARCHAR(16) DEFAULT 'unknown' NOT NULL, 
	last_seen TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_device_tokens_token UNIQUE (expo_push_token), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_device_tokens_org_id ON crm.device_tokens (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_device_tokens_org_user ON crm.device_tokens (org_id, user_id)
""")
    op.execute("""
CREATE TABLE crm.email_accounts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	email VARCHAR(320) NOT NULL, 
	google_refresh_token TEXT NOT NULL, 
	google_access_token TEXT, 
	token_expires_at TIMESTAMP WITH TIME ZONE, 
	scopes TEXT, 
	last_history_id VARCHAR(32), 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_email_account_org_email UNIQUE (org_id, email), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_email_accounts_org_id ON crm.email_accounts (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_accounts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	account_class VARCHAR(16) NOT NULL, 
	normal_balance VARCHAR(6) NOT NULL, 
	is_active BOOLEAN DEFAULT 'true' NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_accounts_org_id UNIQUE (org_id, id), 
	CONSTRAINT uq_crm_finance_accounts_org_code UNIQUE (org_id, code), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_accounts_org_id ON crm.finance_accounts (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_acquisition_channels (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	channel_key VARCHAR(40) NOT NULL, 
	display_name VARCHAR(120) NOT NULL, 
	sort_order INTEGER DEFAULT '100' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_acq_channel UNIQUE (org_id, channel_key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_acquisition_channels_org_id ON crm.finance_acquisition_channels (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_channel_spend (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	month DATE NOT NULL, 
	channel_key VARCHAR(40) NOT NULL, 
	spend_label VARCHAR(160) DEFAULT '' NOT NULL, 
	spend_cents BIGINT DEFAULT '0' NOT NULL, 
	notes TEXT, 
	source VARCHAR(32) DEFAULT 'manual' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_channel_spend UNIQUE (org_id, month, channel_key, spend_label), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_channel_spend_org_id ON crm.finance_channel_spend (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_channel_spend_org_month ON crm.finance_channel_spend (org_id, month)
""")
    op.execute("""
CREATE TABLE crm.finance_journal_entries (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	entry_date DATE NOT NULL, 
	month DATE NOT NULL, 
	memo TEXT, 
	total_debit_cents BIGINT NOT NULL, 
	total_credit_cents BIGINT NOT NULL, 
	reverses_entry_id UUID, 
	source_kind VARCHAR(64), 
	source_ref VARCHAR(255), 
	posted_txid xid8 DEFAULT pg_current_xact_id() NOT NULL, 
	created_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_journal_entries_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id, reverses_entry_id) REFERENCES crm.finance_journal_entries (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_journal_entries_org_id ON crm.finance_journal_entries (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_journal_entries_org_month ON crm.finance_journal_entries (org_id, month)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_finance_journal_entries_reversal ON crm.finance_journal_entries (org_id, reverses_entry_id) WHERE reverses_entry_id IS NOT NULL
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_finance_journal_entries_source ON crm.finance_journal_entries (org_id, source_kind, source_ref) WHERE source_ref IS NOT NULL
""")
    op.execute("""
CREATE TABLE crm.finance_ledger (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	source_id VARCHAR(255) NOT NULL, 
	month DATE NOT NULL, 
	entry_date DATE NOT NULL, 
	business_unit VARCHAR(40) DEFAULT 'internal_shared' NOT NULL, 
	category VARCHAR(40) DEFAULT 'uncategorized' NOT NULL, 
	subcategory VARCHAR(64), 
	vendor_or_customer VARCHAR(255), 
	revenue_cents BIGINT DEFAULT '0' NOT NULL, 
	expense_cents BIGINT DEFAULT '0' NOT NULL, 
	needs_review BOOLEAN DEFAULT 'false' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_ledger UNIQUE (org_id, source, source_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_ledger_org_id ON crm.finance_ledger (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_ledger_org_month ON crm.finance_ledger (org_id, month)
""")
    op.execute("""
CREATE TABLE crm.finance_month_close_events (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	month DATE NOT NULL, 
	action VARCHAR(32) NOT NULL, 
	from_status VARCHAR(20), 
	to_status VARCHAR(20), 
	actor VARCHAR(80) NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	notes TEXT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_month_close_events_org_id ON crm.finance_month_close_events (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_month_close_events_org_month ON crm.finance_month_close_events (org_id, month)
""")
    op.execute("""
CREATE TABLE crm.finance_month_closes (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	month DATE NOT NULL, 
	status VARCHAR(20) DEFAULT 'draft' NOT NULL, 
	reviewed_by VARCHAR(64), 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	notes TEXT, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_month_close UNIQUE (org_id, month), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_month_closes_org ON crm.finance_month_closes (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_month_closes_org_id ON crm.finance_month_closes (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_payroll_adjustments (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	month DATE NOT NULL, 
	payee_key VARCHAR(64) DEFAULT 'scott' NOT NULL, 
	label VARCHAR(160), 
	amount_cents BIGINT DEFAULT '0' NOT NULL, 
	note TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_payroll_adjustment UNIQUE (org_id, month, payee_key, label), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_payroll_adjustments_org_id ON crm.finance_payroll_adjustments (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_product_business_unit_map (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	stripe_product_id VARCHAR(255) NOT NULL, 
	business_unit VARCHAR(40) NOT NULL, 
	is_active BOOLEAN DEFAULT 'true' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_product_bu UNIQUE (org_id, stripe_product_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_product_business_unit_map_org_id ON crm.finance_product_business_unit_map (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_transaction_overrides (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	plaid_transaction_id VARCHAR(255) NOT NULL, 
	business_unit VARCHAR(40), 
	category VARCHAR(40), 
	subcategory VARCHAR(64), 
	vendor_name VARCHAR(255), 
	include_in_pnl BOOLEAN, 
	is_transfer BOOLEAN, 
	review_status VARCHAR(32), 
	note TEXT, 
	reviewed_by VARCHAR(64), 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_txn_override UNIQUE (org_id, plaid_transaction_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_transaction_overrides_org_id ON crm.finance_transaction_overrides (org_id)
""")
    op.execute("""
CREATE TABLE crm.forms (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	slug VARCHAR(64) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	schema JSONB NOT NULL, 
	settings JSONB NOT NULL, 
	view_count BIGINT NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	UNIQUE (slug)
)
""")
    op.execute("""
CREATE INDEX ix_crm_forms_org ON crm.forms (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_forms_org_id ON crm.forms (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_forms_org_status ON crm.forms (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.funnel (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	slug VARCHAR(128) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	template_kind VARCHAR(40), 
	theme JSONB, 
	status VARCHAR(20) NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_funnel_org_slug UNIQUE (org_id, slug), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_org ON crm.funnel (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_org_id ON crm.funnel (org_id)
""")
    op.execute("""
CREATE TABLE crm.funnel_jobs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	status VARCHAR NOT NULL, 
	source_type VARCHAR NOT NULL, 
	business_name VARCHAR, 
	slug VARCHAR, 
	niche VARCHAR, 
	demo_url VARCHAR, 
	funnel_url VARCHAR, 
	config JSONB NOT NULL, 
	progress_step VARCHAR, 
	error_message TEXT, 
	logs TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_jobs_org_status ON crm.funnel_jobs (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.gbp_location_ownership (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	location_resource_name TEXT NOT NULL, 
	place_id TEXT, 
	status VARCHAR(16) NOT NULL, 
	verification_method VARCHAR(32) NOT NULL, 
	verified_at TIMESTAMP WITH TIME ZONE, 
	created_by VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_gbp_location_ownership_org ON crm.gbp_location_ownership (org_id, status)
""")
    op.execute("""
CREATE INDEX ix_crm_gbp_location_ownership_org_id ON crm.gbp_location_ownership (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_gbp_location_ownership_resource ON crm.gbp_location_ownership (location_resource_name)
""")
    op.execute("""
CREATE TABLE crm.geo_tracked_prompts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	brand TEXT NOT NULL, 
	aliases JSONB NOT NULL, 
	niche TEXT NOT NULL, 
	state VARCHAR(64) NOT NULL, 
	domain TEXT NOT NULL, 
	cities JSONB NOT NULL, 
	services JSONB NOT NULL, 
	competitors JSONB NOT NULL, 
	max_city_prompts INTEGER NOT NULL, 
	max_service_city_prompts INTEGER NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_geo_tracked_prompts_org_id ON crm.geo_tracked_prompts (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX ux_geo_prompts_org ON crm.geo_tracked_prompts (org_id) WHERE status = 'active'
""")
    op.execute("""
CREATE TABLE crm.geo_visibility_runs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	engine VARCHAR(32) NOT NULL, 
	queries INTEGER NOT NULL, 
	presence_rate FLOAT NOT NULL, 
	avg_sov FLOAT NOT NULL, 
	citation_rate FLOAT NOT NULL, 
	avg_position FLOAT, 
	top_competitors JSONB NOT NULL, 
	meta JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_geo_visibility_runs_org_id ON crm.geo_visibility_runs (org_id)
""")
    op.execute("""
CREATE INDEX ix_geo_runs_org_engine_time ON crm.geo_visibility_runs (org_id, engine, created_at)
""")
    op.execute("""
CREATE TABLE crm.intake_form_defs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	version INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	questions JSONB NOT NULL, 
	meta JSONB, 
	created_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_intake_form_defs_org_version UNIQUE (org_id, version), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_intake_form_defs_org_id ON crm.intake_form_defs (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_intake_form_defs_org_active ON crm.intake_form_defs (org_id) WHERE status = 'active'
""")
    op.execute("""
CREATE TABLE crm.kb_articles (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	content TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_articles_org ON crm.kb_articles (org_id, status)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_articles_org_id ON crm.kb_articles (org_id)
""")
    op.execute("""
CREATE TABLE crm.lost_reasons (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	position INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_lost_reason_org_name UNIQUE (org_id, name), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_lost_reasons_org_id ON crm.lost_reasons (org_id)
""")
    op.execute("""
CREATE TABLE crm.object_associations (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	object_key_a VARCHAR(60) NOT NULL, 
	record_a UUID NOT NULL, 
	object_key_b VARCHAR(60) NOT NULL, 
	record_b UUID NOT NULL, 
	association_type VARCHAR(60) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_obj_assoc UNIQUE (org_id, object_key_a, record_a, object_key_b, record_b, association_type), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_obj_assoc_a ON crm.object_associations (org_id, object_key_a, record_a)
""")
    op.execute("""
CREATE INDEX ix_crm_obj_assoc_b ON crm.object_associations (org_id, object_key_b, record_b)
""")
    op.execute("""
CREATE INDEX ix_crm_object_associations_org_id ON crm.object_associations (org_id)
""")
    op.execute("""
CREATE TABLE crm.offer_addons (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(60) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	summary TEXT, 
	monthly_cents INTEGER NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	allowed_modes JSONB NOT NULL, 
	onboarding_steps JSONB NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_offer_addons_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_offer_addons_org_id ON crm.offer_addons (org_id)
""")
    op.execute("""
CREATE TABLE crm.offer_onetime_addons (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(60) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	summary TEXT, 
	amount_cents INTEGER NOT NULL, 
	prepay_amount_cents INTEGER NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	prepay_modes JSONB NOT NULL, 
	assumed_close TEXT, 
	onboarding_steps JSONB NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_offer_onetime_addons_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_offer_onetime_addons_org_id ON crm.offer_onetime_addons (org_id)
""")
    op.execute("""
CREATE TABLE crm.offers (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(60) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	summary TEXT, 
	monthly_cents INTEGER NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	billing_modes JSONB NOT NULL, 
	funnel_key VARCHAR(60), 
	guarantee TEXT, 
	value_stack JSONB NOT NULL, 
	stripe_refs JSONB NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_offers_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_offers_org_id ON crm.offers (org_id)
""")
    op.execute("""
CREATE TABLE crm.onboarding_intake (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	data JSONB NOT NULL, 
	submitted BOOLEAN NOT NULL, 
	submitted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (org_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE TABLE crm.payroll_comp_overrides (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	month DATE NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	stripe_customer_id VARCHAR(255) NOT NULL, 
	payee_key VARCHAR(64) DEFAULT 'scott' NOT NULL, 
	eligible BOOLEAN, 
	payout_rate NUMERIC(6, 4), 
	one_time_rate NUMERIC(6, 4), 
	note TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_payroll_comp_override UNIQUE (org_id, month, account_key, stripe_customer_id, payee_key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_payroll_comp_overrides_org_id ON crm.payroll_comp_overrides (org_id)
""")
    op.execute("""
CREATE TABLE crm.permission_sets (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description VARCHAR(500), 
	role_kind VARCHAR(32) NOT NULL, 
	matrix JSONB NOT NULL, 
	is_system BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_permission_sets_org_name UNIQUE (org_id, name), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_permission_sets_org_id ON crm.permission_sets (org_id)
""")
    op.execute("""
CREATE TABLE crm.pipelines (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	position INTEGER DEFAULT '0' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_pipelines_org_id ON crm.pipelines (org_id)
""")
    op.execute("""
CREATE TABLE crm.plaid_items (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	item_id VARCHAR(255) NOT NULL, 
	access_token TEXT NOT NULL, 
	institution VARCHAR(255), 
	transactions_cursor TEXT, 
	status VARCHAR(20) DEFAULT 'active' NOT NULL, 
	error_code VARCHAR(64), 
	last_synced_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_plaid_items_item UNIQUE (item_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_plaid_items_org ON crm.plaid_items (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_plaid_items_org_id ON crm.plaid_items (org_id)
""")
    op.execute("""
CREATE TABLE crm.pm_boards (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name TEXT NOT NULL, 
	prefix VARCHAR(12) NOT NULL, 
	next_seq INTEGER NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_boards_org ON crm.pm_boards (org_id)
""")
    op.execute("""
CREATE TABLE crm.pm_labels (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	color VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_pm_label_org_name UNIQUE (org_id, name), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE TABLE crm.price_book_items (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	kind VARCHAR(20) NOT NULL, 
	unit VARCHAR(40) NOT NULL, 
	unit_price_cents BIGINT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	tax_rate_bp INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_price_book_items_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_price_book_items_org ON crm.price_book_items (org_id, active)
""")
    op.execute("""
CREATE INDEX ix_crm_price_book_items_org_id ON crm.price_book_items (org_id)
""")
    op.execute("""
CREATE TABLE crm.snapshots (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	payload JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_snapshot_org_created ON crm.snapshots (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_snapshots_org_id ON crm.snapshots (org_id)
""")
    op.execute("""
CREATE TABLE crm.social_accounts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	integration_id VARCHAR(128) NOT NULL, 
	platform VARCHAR(32) NOT NULL, 
	name VARCHAR(255), 
	avatar_url TEXT, 
	active BOOLEAN NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_social_accounts_org_id ON crm.social_accounts (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_social_accounts_active_integration ON crm.social_accounts (integration_id) WHERE active
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_social_accounts_org_integration ON crm.social_accounts (org_id, integration_id)
""")
    op.execute("""
CREATE TABLE crm.social_posts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	title VARCHAR(255), 
	body TEXT NOT NULL, 
	channels JSONB NOT NULL, 
	media_urls JSONB, 
	scheduled_at TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(20) NOT NULL, 
	provider_refs JSONB, 
	error TEXT, 
	meta JSONB, 
	claimed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_social_posts_due ON crm.social_posts (status, scheduled_at)
""")
    op.execute("""
CREATE INDEX ix_crm_social_posts_org_id ON crm.social_posts (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_social_posts_org_status ON crm.social_posts (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.stripe_accounts (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	display_name VARCHAR(255) NOT NULL, 
	env_key_name VARCHAR(64), 
	default_business_unit VARCHAR(40), 
	is_active BOOLEAN DEFAULT 'true' NOT NULL, 
	last_synced_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_stripe_accounts UNIQUE (org_id, account_key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_accounts_org_id ON crm.stripe_accounts (org_id)
""")
    op.execute("""
CREATE TABLE crm.stripe_balance_transactions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	stripe_balance_transaction_id VARCHAR(255) NOT NULL, 
	type VARCHAR(64), 
	reporting_category VARCHAR(64), 
	amount_cents BIGINT DEFAULT '0' NOT NULL, 
	fee_cents BIGINT DEFAULT '0' NOT NULL, 
	net_cents BIGINT DEFAULT '0' NOT NULL, 
	currency VARCHAR(8) DEFAULT 'usd' NOT NULL, 
	source_id VARCHAR(255), 
	description TEXT, 
	available_on TIMESTAMP WITH TIME ZONE, 
	created_at_stripe TIMESTAMP WITH TIME ZONE, 
	synced_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_stripe_bal_txns UNIQUE (org_id, account_key, stripe_balance_transaction_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_bal_org_created ON crm.stripe_balance_transactions (org_id, created_at_stripe)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_balance_transactions_org_id ON crm.stripe_balance_transactions (org_id)
""")
    op.execute("""
CREATE TABLE crm.stripe_invoices (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	stripe_invoice_id VARCHAR(255) NOT NULL, 
	stripe_customer_id VARCHAR(255), 
	customer_name VARCHAR(255), 
	customer_email VARCHAR(255), 
	status VARCHAR(32), 
	amount_due_cents BIGINT DEFAULT '0' NOT NULL, 
	amount_paid_cents BIGINT DEFAULT '0' NOT NULL, 
	subtotal_cents BIGINT DEFAULT '0' NOT NULL, 
	recurring_cents BIGINT DEFAULT '0' NOT NULL, 
	one_time_cents BIGINT DEFAULT '0' NOT NULL, 
	currency VARCHAR(8) DEFAULT 'usd' NOT NULL, 
	paid_at TIMESTAMP WITH TIME ZONE, 
	created_at_stripe TIMESTAMP WITH TIME ZONE, 
	hosted_invoice_url TEXT, 
	business_unit VARCHAR(40), 
	product_summary VARCHAR(500), 
	metadata JSONB, 
	synced_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_stripe_invoices UNIQUE (org_id, account_key, stripe_invoice_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_invoices_cust ON crm.stripe_invoices (org_id, stripe_customer_id)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_invoices_org_id ON crm.stripe_invoices (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_invoices_org_paid ON crm.stripe_invoices (org_id, paid_at)
""")
    op.execute("""
CREATE TABLE crm.stripe_subscriptions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_key VARCHAR(64) NOT NULL, 
	stripe_subscription_id VARCHAR(255) NOT NULL, 
	stripe_customer_id VARCHAR(255), 
	customer_name VARCHAR(255), 
	customer_email VARCHAR(255), 
	status VARCHAR(32), 
	current_period_start TIMESTAMP WITH TIME ZONE, 
	current_period_end TIMESTAMP WITH TIME ZONE, 
	canceled_at TIMESTAMP WITH TIME ZONE, 
	monthly_amount_cents BIGINT DEFAULT '0' NOT NULL, 
	business_unit VARCHAR(40), 
	product_summary VARCHAR(500), 
	metadata JSONB, 
	synced_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_stripe_subscriptions UNIQUE (org_id, account_key, stripe_subscription_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_subs_org_status ON crm.stripe_subscriptions (org_id, status)
""")
    op.execute("""
CREATE INDEX ix_crm_stripe_subscriptions_org_id ON crm.stripe_subscriptions (org_id)
""")
    op.execute("""
CREATE TABLE crm.tags (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	color VARCHAR(20), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_tag_org_name UNIQUE (org_id, name), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_tags_org_id ON crm.tags (org_id)
""")
    op.execute("""
CREATE TABLE crm.team_channels (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	display_name VARCHAR(160), 
	description TEXT, 
	kind VARCHAR(16) NOT NULL, 
	is_private BOOLEAN NOT NULL, 
	is_archived BOOLEAN NOT NULL, 
	purpose VARCHAR(64), 
	category VARCHAR(32), 
	sort_order INTEGER NOT NULL, 
	meta JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by VARCHAR(80), 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_team_channels_org_id ON crm.team_channels (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_team_channel_org_name ON crm.team_channels (org_id, name)
""")
    op.execute("""
CREATE TABLE crm.tenants (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	location_id VARCHAR(64) NOT NULL, 
	primary_number VARCHAR(20), 
	sms_number VARCHAR(20), 
	agent_config JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (org_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	UNIQUE (location_id)
)
""")
    op.execute("""
CREATE TABLE crm.trigger_links (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	slug VARCHAR(64) NOT NULL, 
	code VARCHAR(24) NOT NULL, 
	destination_url TEXT NOT NULL, 
	meta JSONB, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_trigger_links_org_slug UNIQUE (org_id, slug), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	UNIQUE (code)
)
""")
    op.execute("""
CREATE INDEX ix_crm_trigger_links_org ON crm.trigger_links (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_trigger_links_org_id ON crm.trigger_links (org_id)
""")
    op.execute("""
CREATE TABLE crm.usage_rollups (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	day DATE NOT NULL, 
	metric VARCHAR(30) NOT NULL, 
	quantity NUMERIC(14, 4) NOT NULL, 
	cost_usd NUMERIC(12, 4), 
	stripe_reported_at TIMESTAMP WITH TIME ZONE, 
	report_token VARCHAR(64), 
	pending_delta NUMERIC(14, 4), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_usage_rollup_org_day_metric UNIQUE (org_id, day, metric), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_usage_rollup_org_day ON crm.usage_rollups (org_id, day)
""")
    op.execute("""
CREATE INDEX ix_crm_usage_rollup_unreported ON crm.usage_rollups (org_id, stripe_reported_at)
""")
    op.execute("""
CREATE INDEX ix_crm_usage_rollups_org_id ON crm.usage_rollups (org_id)
""")
    op.execute("""
CREATE TABLE crm.wallets (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	balance_cents BIGINT DEFAULT 0 NOT NULL, 
	wallet_opened_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	currency CHAR(3) DEFAULT 'usd' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_wallets_org UNIQUE (org_id), 
	CONSTRAINT uq_crm_wallets_org_id UNIQUE (org_id, id), 
	CONSTRAINT ck_crm_wallets_balance_nonneg CHECK (balance_cents >= 0), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE TABLE crm.ad_launches (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	connection_id UUID, 
	template_id UUID, 
	provider VARCHAR(20) NOT NULL, 
	name VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	budget_cents BIGINT NOT NULL, 
	answers JSONB NOT NULL, 
	external_ids JSONB NOT NULL, 
	utm JSONB, 
	error TEXT, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(connection_id) REFERENCES crm.ad_connections (id) ON DELETE SET NULL, 
	FOREIGN KEY(template_id) REFERENCES crm.ad_templates (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_launches_org_id ON crm.ad_launches (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_ad_launches_org_status ON crm.ad_launches (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.agent_runs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID, 
	agent_name VARCHAR(50) NOT NULL, 
	trigger VARCHAR(30) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	input JSONB, 
	output JSONB, 
	tokens_in INTEGER NOT NULL, 
	tokens_out INTEGER NOT NULL, 
	cost_usd NUMERIC(10, 4), 
	error TEXT, 
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_agent_runs_contact_id ON crm.agent_runs (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_agent_runs_org_id ON crm.agent_runs (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_agentrun_org_started ON crm.agent_runs (org_id, started_at)
""")
    op.execute("""
CREATE TABLE crm.availability_schedules (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	calendar_id UUID NOT NULL, 
	member_user_id UUID, 
	timezone VARCHAR(64) NOT NULL, 
	weekly JSONB NOT NULL, 
	overrides JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_id) REFERENCES crm.calendars (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_avail_cal ON crm.availability_schedules (calendar_id)
""")
    op.execute("""
CREATE INDEX ix_crm_avail_cal_member ON crm.availability_schedules (calendar_id, member_user_id)
""")
    op.execute("""
CREATE INDEX ix_crm_availability_schedules_org_id ON crm.availability_schedules (org_id)
""")
    op.execute("""
CREATE TABLE crm.calendar_members (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	calendar_id UUID NOT NULL, 
	member_user_id UUID NOT NULL, 
	priority NUMERIC(2, 1) NOT NULL, 
	is_primary BOOLEAN NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	sync_config JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_calmember_cal_user UNIQUE (calendar_id, member_user_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_id) REFERENCES crm.calendars (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_calendar_members_org_id ON crm.calendar_members (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_calmember_cal ON crm.calendar_members (calendar_id)
""")
    op.execute("""
CREATE TABLE crm.calendar_resources (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	calendar_id UUID NOT NULL, 
	key VARCHAR(120) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT, 
	quantity INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_calendar_resources_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_id) REFERENCES crm.calendars (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_calendar_resources_cal ON crm.calendar_resources (calendar_id)
""")
    op.execute("""
CREATE INDEX ix_crm_calendar_resources_org ON crm.calendar_resources (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_calendar_resources_org_id ON crm.calendar_resources (org_id)
""")
    op.execute("""
CREATE TABLE crm.checkout_links (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	token VARCHAR(80) NOT NULL, 
	offer_id UUID NOT NULL, 
	billing_mode VARCHAR(40) NOT NULL, 
	custom_amount_cents INTEGER, 
	status VARCHAR(20) NOT NULL, 
	client_ref VARCHAR(255), 
	prefill_email VARCHAR(255), 
	created_by VARCHAR(80), 
	expires_at TIMESTAMP WITH TIME ZONE, 
	provisioned_org_id UUID, 
	meta JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_checkout_links_token UNIQUE (token), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(offer_id) REFERENCES crm.offers (id) ON DELETE CASCADE, 
	FOREIGN KEY(provisioned_org_id) REFERENCES crm.organizations (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_checkout_links_offer ON crm.checkout_links (offer_id)
""")
    op.execute("""
CREATE INDEX ix_crm_checkout_links_org_status ON crm.checkout_links (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.connector_revenue (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	source VARCHAR(40) NOT NULL, 
	external_id VARCHAR(255) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	contact_id UUID, 
	amount_cents BIGINT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	occurred_at TIMESTAMP WITH TIME ZONE, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_connector_revenue UNIQUE (org_id, source, kind, external_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_revenue_contact ON crm.connector_revenue (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_revenue_org ON crm.connector_revenue (org_id, occurred_at)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_revenue_org_id ON crm.connector_revenue (org_id)
""")
    op.execute("""
CREATE TABLE crm.connector_sync_runs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	account_id UUID NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	lease_owner TEXT, 
	lease_until TIMESTAMP WITH TIME ZONE, 
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	outcome VARCHAR(20) DEFAULT 'running' NOT NULL, 
	reason TEXT, 
	counters JSONB DEFAULT '{}'::jsonb NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_crm_connector_sync_runs_account FOREIGN KEY(org_id, account_id) REFERENCES crm.connector_accounts (org_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE UNIQUE INDEX ux_crm_connector_sync_runs_active ON crm.connector_sync_runs (org_id, account_id, kind) WHERE finished_at IS NULL
""")
    op.execute("""
CREATE TABLE crm.connector_webhook_events (
	id UUID NOT NULL, 
	org_id UUID, 
	account_id UUID, 
	provider VARCHAR(40) NOT NULL, 
	provider_account_id VARCHAR(255) DEFAULT '' NOT NULL, 
	topic VARCHAR(60) NOT NULL, 
	item_id VARCHAR(255) NOT NULL, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	occurred_at_sentineled BOOLEAN DEFAULT false NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	payload JSONB, 
	payload_sha256 CHAR(64), 
	verification JSONB DEFAULT '{}'::jsonb NOT NULL, 
	resolution VARCHAR(32) DEFAULT 'legacy' NOT NULL, 
	attempts INTEGER DEFAULT 0 NOT NULL, 
	lease_owner TEXT, 
	lease_until TIMESTAMP WITH TIME ZONE, 
	next_attempt_at TIMESTAMP WITH TIME ZONE, 
	retention_until TIMESTAMP WITH TIME ZONE DEFAULT (now() + interval '30 days') NOT NULL, 
	minimized_at TIMESTAMP WITH TIME ZONE, 
	error TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	processed_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_crm_connector_webhook_event_account FOREIGN KEY(org_id, account_id) REFERENCES crm.connector_accounts (org_id, id) ON DELETE SET NULL (account_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_connector_webhook_events_org ON crm.connector_webhook_events (org_id, created_at)
""")
    op.execute("""
CREATE UNIQUE INDEX ux_crm_connector_webhook_event_org ON crm.connector_webhook_events (org_id, provider, provider_account_id, topic, item_id, occurred_at) WHERE org_id IS NOT NULL
""")
    op.execute("""
CREATE UNIQUE INDEX ux_crm_connector_webhook_event_quarantine ON crm.connector_webhook_events (provider, provider_account_id, topic, item_id, occurred_at) WHERE org_id IS NULL
""")
    op.execute("""
CREATE TABLE crm.consent_record (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID, 
	channel VARCHAR(8) NOT NULL, 
	status VARCHAR(8) NOT NULL, 
	source VARCHAR(40), 
	note TEXT, 
	meta JSONB, 
	actor VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_consent_record_contact_id ON crm.consent_record (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_consent_record_org_id ON crm.consent_record (org_id)
""")
    op.execute("""
CREATE TABLE crm.conversations (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	channel VARCHAR(20) NOT NULL, 
	last_message_at TIMESTAMP WITH TIME ZONE, 
	last_message_preview VARCHAR(280), 
	unread_count INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	starred BOOLEAN NOT NULL, 
	assigned_to UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_conv_contact_channel UNIQUE (org_id, contact_id, channel), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_conv_org_last ON crm.conversations (org_id, last_message_at)
""")
    op.execute("""
CREATE INDEX ix_crm_conv_org_starred ON crm.conversations (org_id) WHERE starred
""")
    op.execute("""
CREATE INDEX ix_crm_conversations_contact_id ON crm.conversations (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_conversations_org_id ON crm.conversations (org_id)
""")
    op.execute("""
CREATE TABLE crm.custom_fields (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	key VARCHAR(100) NOT NULL, 
	label VARCHAR(255) NOT NULL, 
	field_type VARCHAR(30) NOT NULL, 
	entity VARCHAR(20) NOT NULL, 
	options JSONB, 
	folder_id UUID, 
	position INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_cf_org_key UNIQUE (org_id, key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(folder_id) REFERENCES crm.custom_field_folders (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_custom_fields_org_id ON crm.custom_fields (org_id)
""")
    op.execute("""
CREATE TABLE crm.custom_object_records (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	object_id UUID NOT NULL, 
	contact_id UUID, 
	data JSONB NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(object_id) REFERENCES crm.custom_objects (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_cobj_records_contact ON crm.custom_object_records (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_cobj_records_obj ON crm.custom_object_records (org_id, object_id)
""")
    op.execute("""
CREATE INDEX ix_crm_custom_object_records_org_id ON crm.custom_object_records (org_id)
""")
    op.execute("""
CREATE TABLE crm.event_types (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	calendar_id UUID NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	slug VARCHAR(120) NOT NULL, 
	description TEXT, 
	duration_min INTEGER NOT NULL, 
	slot_interval_min INTEGER NOT NULL, 
	pre_buffer_min INTEGER NOT NULL, 
	post_buffer_min INTEGER NOT NULL, 
	min_notice_min INTEGER NOT NULL, 
	booking_range_days INTEGER NOT NULL, 
	per_slot_cap INTEGER NOT NULL, 
	per_day_cap INTEGER, 
	location_config JSONB, 
	form_fields JSONB, 
	allow_reschedule BOOLEAN NOT NULL, 
	allow_cancel BOOLEAN NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_event_types_org_slug UNIQUE (org_id, slug), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_id) REFERENCES crm.calendars (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_event_types_cal ON crm.event_types (calendar_id)
""")
    op.execute("""
CREATE INDEX ix_crm_event_types_org_id ON crm.event_types (org_id)
""")
    op.execute("""
CREATE TABLE crm.finance_journal_lines (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	entry_id UUID NOT NULL, 
	account_id UUID NOT NULL, 
	line_no SMALLINT NOT NULL, 
	debit_cents BIGINT DEFAULT '0' NOT NULL, 
	credit_cents BIGINT DEFAULT '0' NOT NULL, 
	business_unit VARCHAR(40) DEFAULT 'internal_shared' NOT NULL, 
	memo TEXT, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_finance_journal_lines_no UNIQUE (org_id, entry_id, line_no), 
	FOREIGN KEY(org_id, entry_id) REFERENCES crm.finance_journal_entries (org_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id, account_id) REFERENCES crm.finance_accounts (org_id, id) ON DELETE RESTRICT, 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_journal_lines_account ON crm.finance_journal_lines (org_id, account_id)
""")
    op.execute("""
CREATE INDEX ix_crm_finance_journal_lines_org_id ON crm.finance_journal_lines (org_id)
""")
    op.execute("""
CREATE TABLE crm.form_submissions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	form_id UUID NOT NULL, 
	contact_id UUID, 
	data JSONB, 
	utm JSONB, 
	page_url TEXT, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(form_id) REFERENCES crm.forms (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_form_submissions_contact ON crm.form_submissions (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_form_submissions_form_created ON crm.form_submissions (form_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_form_submissions_org_created ON crm.form_submissions (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_form_submissions_org_id ON crm.form_submissions (org_id)
""")
    op.execute("""
CREATE TABLE crm.funnel_session (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	funnel_id UUID NOT NULL, 
	visitor_id VARCHAR(128), 
	answers JSONB NOT NULL, 
	score INTEGER NOT NULL, 
	qualified BOOLEAN NOT NULL, 
	captured_contact_id UUID, 
	utm JSONB, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(funnel_id) REFERENCES crm.funnel (id) ON DELETE CASCADE, 
	FOREIGN KEY(captured_contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_session_funnel ON crm.funnel_session (funnel_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_session_org ON crm.funnel_session (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_session_org_id ON crm.funnel_session (org_id)
""")
    op.execute("""
CREATE TABLE crm.funnel_step (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	funnel_id UUID NOT NULL, 
	order_index INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	config JSONB NOT NULL, 
	score_weights JSONB, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(funnel_id) REFERENCES crm.funnel (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_step_funnel ON crm.funnel_step (funnel_id, order_index)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_step_org ON crm.funnel_step (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_step_org_id ON crm.funnel_step (org_id)
""")
    op.execute("""
CREATE TABLE crm.geo_query_results (
	id UUID NOT NULL, 
	run_id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	engine VARCHAR(32) NOT NULL, 
	query TEXT NOT NULL, 
	city TEXT NOT NULL, 
	service TEXT NOT NULL, 
	kind VARCHAR(24) NOT NULL, 
	brand_appeared BOOLEAN NOT NULL, 
	position INTEGER, 
	citation_present BOOLEAN NOT NULL, 
	sov FLOAT NOT NULL, 
	competitors_named JSONB NOT NULL, 
	answer_chars INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES crm.geo_visibility_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_geo_qres_org_time ON crm.geo_query_results (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_geo_qres_run ON crm.geo_query_results (run_id)
""")
    op.execute("""
CREATE TABLE crm.kb_chunks (
	id UUID NOT NULL, 
	article_id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	chunk_index INTEGER NOT NULL, 
	content TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_kb_chunk_article_index UNIQUE (article_id, chunk_index), 
	FOREIGN KEY(article_id) REFERENCES crm.kb_articles (id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_chunks_article ON crm.kb_chunks (article_id, chunk_index)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_chunks_article_id ON crm.kb_chunks (article_id)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_chunks_org ON crm.kb_chunks (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_kb_chunks_org_id ON crm.kb_chunks (org_id)
""")
    op.execute("""
CREATE TABLE crm.lead_charges (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	rate_cents INTEGER NOT NULL, 
	channel VARCHAR(30), 
	source VARCHAR(60), 
	qualified BOOLEAN NOT NULL, 
	qualify_reason JSONB NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	stripe_invoice_item_id VARCHAR(255), 
	charged_at TIMESTAMP WITH TIME ZONE, 
	captured_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_lead_charge_contact UNIQUE (org_id, contact_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_lead_charge_org_captured ON crm.lead_charges (org_id, captured_at)
""")
    op.execute("""
CREATE INDEX ix_crm_lead_charge_org_status ON crm.lead_charges (org_id, status)
""")
    op.execute("""
CREATE INDEX ix_crm_lead_charges_org_id ON crm.lead_charges (org_id)
""")
    op.execute("""
CREATE TABLE crm.org_members (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	role VARCHAR(50) NOT NULL, 
	permission_set_id UUID, 
	assigned_data_only BOOLEAN NOT NULL, 
	is_client BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_org_member UNIQUE (org_id, user_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(permission_set_id) REFERENCES crm.permission_sets (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_org_members_user_id ON crm.org_members (user_id)
""")
    op.execute("""
CREATE TABLE crm.pm_tasks (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	board_id UUID NOT NULL, 
	seq INTEGER NOT NULL, 
	identifier VARCHAR(40) NOT NULL, 
	title TEXT NOT NULL, 
	description TEXT, 
	state VARCHAR(16) NOT NULL, 
	priority VARCHAR(10) NOT NULL, 
	assignee_id UUID, 
	start_date DATE, 
	due_date DATE, 
	position FLOAT NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_pm_task_board_seq UNIQUE (board_id, seq), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(board_id) REFERENCES crm.pm_boards (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_task_assignee ON crm.pm_tasks (org_id, assignee_id)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_task_board_state ON crm.pm_tasks (org_id, board_id, state, position)
""")
    op.execute("""
CREATE TABLE crm.property (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID, 
	address_line1 TEXT, 
	city TEXT, 
	state VARCHAR(64), 
	postal_code VARCHAR(32), 
	geo_lat NUMERIC(10, 7), 
	geo_lng NUMERIC(10, 7), 
	lot_area_sqft INTEGER, 
	measured_areas JSONB, 
	measurement_source VARCHAR(20), 
	polygon JSONB, 
	place_id TEXT, 
	access_notes TEXT, 
	notes TEXT, 
	service_history_summary JSONB, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_property_org ON crm.property (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_property_org_contact ON crm.property (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_property_org_id ON crm.property (org_id)
""")
    op.execute("""
CREATE TABLE crm.scheduled_actions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID, 
	run_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	action JSONB NOT NULL, 
	status TEXT NOT NULL, 
	dedupe_key TEXT, 
	rule_key TEXT, 
	attempts INTEGER NOT NULL, 
	last_error TEXT, 
	claimed_at TIMESTAMP WITH TIME ZONE, 
	leased_until TIMESTAMP WITH TIME ZONE, 
	attempt_history JSONB DEFAULT '[]' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_sched_pending_run_at ON crm.scheduled_actions (status, run_at) WHERE status = 'pending'
""")
    op.execute("""
CREATE INDEX ix_crm_scheduled_actions_org_id ON crm.scheduled_actions (org_id)
""")
    op.execute("""
CREATE TABLE crm.stages (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	pipeline_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	position INTEGER NOT NULL, 
	win_probability INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(pipeline_id) REFERENCES crm.pipelines (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_stages_org_id ON crm.stages (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_stages_pipeline_pos ON crm.stages (pipeline_id, position)
""")
    op.execute("""
CREATE TABLE crm.suppression_event (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	action VARCHAR(8) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	value VARCHAR(320) NOT NULL, 
	contact_id UUID, 
	reason TEXT, 
	actor VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_suppression_event_contact_id ON crm.suppression_event (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_suppression_event_org_id ON crm.suppression_event (org_id)
""")
    op.execute("""
CREATE TABLE crm.team_members (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	channel_id UUID NOT NULL, 
	principal VARCHAR(80) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	last_read_seq BIGINT NOT NULL, 
	muted BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(channel_id) REFERENCES crm.team_channels (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_team_member ON crm.team_members (channel_id, principal)
""")
    op.execute("""
CREATE TABLE crm.team_messages (
	id UUID NOT NULL, 
	seq BIGINT GENERATED ALWAYS AS IDENTITY, 
	org_id UUID NOT NULL, 
	channel_id UUID NOT NULL, 
	thread_root_id UUID, 
	author VARCHAR(80) NOT NULL, 
	author_name VARCHAR(160), 
	body TEXT, 
	attachments JSONB NOT NULL, 
	mentions JSONB NOT NULL, 
	meta JSONB NOT NULL, 
	edited_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (seq), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(channel_id) REFERENCES crm.team_channels (id) ON DELETE CASCADE, 
	FOREIGN KEY(thread_root_id) REFERENCES crm.team_messages (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_team_msg_channel_seq ON crm.team_messages (channel_id, seq)
""")
    op.execute("""
CREATE INDEX ix_crm_team_msg_org_seq ON crm.team_messages (org_id, seq)
""")
    op.execute("""
CREATE TABLE crm.trigger_link_clicks (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	trigger_link_id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(trigger_link_id) REFERENCES crm.trigger_links (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_trigger_link_clicks_link_created ON crm.trigger_link_clicks (trigger_link_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_trigger_link_clicks_org_created ON crm.trigger_link_clicks (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_trigger_link_clicks_org_id ON crm.trigger_link_clicks (org_id)
""")
    op.execute("""
CREATE TABLE crm.wallet_ledger (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	wallet_id UUID NOT NULL, 
	kind TEXT NOT NULL, 
	amount_cents BIGINT NOT NULL, 
	balance_after_cents BIGINT NOT NULL, 
	requested_amount_cents BIGINT, 
	idempotency_key VARCHAR(200) NOT NULL, 
	source_kind TEXT NOT NULL, 
	source_ref TEXT, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	actor VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_wallet_ledger_org_id UNIQUE (org_id, id), 
	CONSTRAINT uq_crm_wallet_ledger_idem UNIQUE (org_id, idempotency_key), 
	CONSTRAINT fk_crm_wallet_ledger_wallet FOREIGN KEY(org_id, wallet_id) REFERENCES crm.wallets (org_id, id), 
	CONSTRAINT ck_crm_wallet_ledger_kind CHECK (kind IN ('credit', 'debit', 'adjustment')), 
	CONSTRAINT ck_crm_wallet_ledger_amount CHECK ((kind = 'credit' AND amount_cents > 0) OR (kind = 'debit' AND amount_cents < 0) OR (kind = 'adjustment' AND amount_cents <> 0) OR (kind = 'adjustment' AND amount_cents = 0 AND source_kind = 'topup_intent' AND requested_amount_cents > 0)), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_wallet_ledger_history ON crm.wallet_ledger (org_id, wallet_id, created_at DESC)
""")
    op.execute("""
CREATE TABLE crm.activities (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID, 
	conversation_id UUID, 
	kind VARCHAR(30) NOT NULL, 
	direction VARCHAR(10), 
	body TEXT NOT NULL, 
	meta JSONB, 
	actor VARCHAR(80) NOT NULL, 
	provider_message_id VARCHAR(128), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(conversation_id) REFERENCES crm.conversations (id) ON DELETE CASCADE, 
	UNIQUE (provider_message_id)
)
""")
    op.execute("""
CREATE INDEX ix_crm_act_contact_created ON crm.activities (contact_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_act_conv_created ON crm.activities (conversation_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_act_org_created ON crm.activities (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_activities_contact_id ON crm.activities (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_activities_org_id ON crm.activities (org_id)
""")
    op.execute("""
CREATE TABLE crm.event_type_resources (
	id UUID NOT NULL, 
	event_type_id UUID NOT NULL, 
	calendar_resource_id UUID NOT NULL, 
	quantity_required INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_event_type_resource UNIQUE (event_type_id, calendar_resource_id), 
	FOREIGN KEY(event_type_id) REFERENCES crm.event_types (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_resource_id) REFERENCES crm.calendar_resources (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_event_type_resources_et ON crm.event_type_resources (event_type_id)
""")
    op.execute("""
CREATE INDEX ix_crm_event_type_resources_res ON crm.event_type_resources (calendar_resource_id)
""")
    op.execute("""
CREATE TABLE crm.funnel_event (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	funnel_id UUID NOT NULL, 
	session_id UUID, 
	step_id UUID, 
	kind VARCHAR(16) NOT NULL, 
	device VARCHAR(16), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(funnel_id) REFERENCES crm.funnel (id) ON DELETE CASCADE, 
	FOREIGN KEY(session_id) REFERENCES crm.funnel_session (id) ON DELETE CASCADE, 
	FOREIGN KEY(step_id) REFERENCES crm.funnel_step (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_event_funnel_created ON crm.funnel_event (funnel_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_event_org ON crm.funnel_event (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_event_org_id ON crm.funnel_event (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_event_session ON crm.funnel_event (session_id)
""")
    op.execute("""
CREATE TABLE crm.funnel_logic_rule (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	funnel_id UUID NOT NULL, 
	from_step_id UUID, 
	condition JSONB NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	target_step_id UUID, 
	score_delta INTEGER NOT NULL, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(funnel_id) REFERENCES crm.funnel (id) ON DELETE CASCADE, 
	FOREIGN KEY(from_step_id) REFERENCES crm.funnel_step (id) ON DELETE SET NULL, 
	FOREIGN KEY(target_step_id) REFERENCES crm.funnel_step (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_logic_rule_funnel ON crm.funnel_logic_rule (funnel_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_logic_rule_org ON crm.funnel_logic_rule (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_funnel_logic_rule_org_id ON crm.funnel_logic_rule (org_id)
""")
    op.execute("""
CREATE TABLE crm.opportunities (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	pipeline_id UUID NOT NULL, 
	stage_id UUID NOT NULL, 
	title VARCHAR(255), 
	value NUMERIC(12, 2), 
	status VARCHAR(20) NOT NULL, 
	external_id VARCHAR(255), 
	external_source VARCHAR(40), 
	assigned_to UUID, 
	forecast_probability NUMERIC(5, 2), 
	lost_reason_id UUID, 
	position INTEGER NOT NULL, 
	created_by VARCHAR(80), 
	updated_by VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(pipeline_id) REFERENCES crm.pipelines (id) ON DELETE CASCADE, 
	FOREIGN KEY(stage_id) REFERENCES crm.stages (id) ON DELETE CASCADE, 
	FOREIGN KEY(lost_reason_id) REFERENCES crm.lost_reasons (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_opp_org_pipeline_stage ON crm.opportunities (org_id, pipeline_id, stage_id)
""")
    op.execute("""
CREATE INDEX ix_crm_opportunities_contact_id ON crm.opportunities (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_opportunities_org_id ON crm.opportunities (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_opp_org_external ON crm.opportunities (org_id, external_source, external_id) WHERE external_id IS NOT NULL
""")
    op.execute("""
CREATE TABLE crm.pm_feedback (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	task_id UUID, 
	task_ref VARCHAR(40), 
	kind VARCHAR(16) NOT NULL, 
	body TEXT NOT NULL, 
	actor_user_id UUID NOT NULL, 
	actor VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(task_id) REFERENCES crm.pm_tasks (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_feedback_org_created ON crm.pm_feedback (org_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_feedback_org_task_created ON crm.pm_feedback (org_id, task_id, created_at)
""")
    op.execute("""
CREATE TABLE crm.pm_task_labels (
	org_id UUID NOT NULL, 
	task_id UUID NOT NULL, 
	label_id UUID NOT NULL, 
	PRIMARY KEY (task_id, label_id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(task_id) REFERENCES crm.pm_tasks (id) ON DELETE CASCADE, 
	FOREIGN KEY(label_id) REFERENCES crm.pm_labels (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_task_labels_label ON crm.pm_task_labels (org_id, label_id)
""")
    op.execute("""
CREATE TABLE crm.pm_task_triage (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	task_id UUID NOT NULL, 
	outcome VARCHAR(16) NOT NULL, 
	reason TEXT NOT NULL, 
	actor_user_id UUID NOT NULL, 
	actor VARCHAR(80) NOT NULL, 
	idempotency_key VARCHAR(200) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_pm_task_triage_idem UNIQUE (org_id, task_id, idempotency_key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(task_id) REFERENCES crm.pm_tasks (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_pm_task_triage_task ON crm.pm_task_triage (org_id, task_id, created_at)
""")
    op.execute("""
CREATE TABLE crm.team_attachments (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	channel_id UUID, 
	message_id UUID, 
	bucket VARCHAR(128) NOT NULL, 
	object_path TEXT NOT NULL, 
	filename TEXT, 
	size BIGINT NOT NULL, 
	content_type VARCHAR(128) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	purged_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(channel_id) REFERENCES crm.team_channels (id) ON DELETE SET NULL, 
	FOREIGN KEY(message_id) REFERENCES crm.team_messages (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_team_attachments_org_id ON crm.team_attachments (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_team_attachment_object ON crm.team_attachments (bucket, object_path)
""")
    op.execute("""
CREATE TABLE crm.team_reactions (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	message_id UUID NOT NULL, 
	principal VARCHAR(80) NOT NULL, 
	emoji VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(message_id) REFERENCES crm.team_messages (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_team_reaction ON crm.team_reactions (message_id, principal, emoji)
""")
    op.execute("""
CREATE TABLE crm.agent_actions (
	id UUID NOT NULL, 
	run_id UUID NOT NULL, 
	seq INTEGER NOT NULL, 
	tool VARCHAR(50), 
	args JSONB, 
	result JSONB, 
	activity_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES crm.agent_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(activity_id) REFERENCES crm.activities (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_agent_actions_run_id ON crm.agent_actions (run_id)
""")
    op.execute("""
CREATE INDEX ix_crm_agentaction_run ON crm.agent_actions (run_id)
""")
    op.execute("""
CREATE TABLE crm.bookings (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	calendar_id UUID NOT NULL, 
	event_type_id UUID NOT NULL, 
	contact_id UUID, 
	assigned_member_user_id UUID, 
	title VARCHAR(255) NOT NULL, 
	start_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	showed_at TIMESTAMP WITH TIME ZONE, 
	no_show_at TIMESTAMP WITH TIME ZONE, 
	closed_at TIMESTAMP WITH TIME ZONE, 
	source VARCHAR(20) NOT NULL, 
	reschedule_token VARCHAR(64), 
	cancel_token VARCHAR(64), 
	activity_id UUID, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_bookings_resched_tok UNIQUE (reschedule_token), 
	CONSTRAINT uq_crm_bookings_cancel_tok UNIQUE (cancel_token), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_id) REFERENCES crm.calendars (id) ON DELETE CASCADE, 
	FOREIGN KEY(event_type_id) REFERENCES crm.event_types (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE SET NULL, 
	FOREIGN KEY(activity_id) REFERENCES crm.activities (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_bookings_cal_start ON crm.bookings (calendar_id, start_utc)
""")
    op.execute("""
CREATE INDEX ix_crm_bookings_contact ON crm.bookings (contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_bookings_member_start ON crm.bookings (assigned_member_user_id, start_utc)
""")
    op.execute("""
CREATE INDEX ix_crm_bookings_org_id ON crm.bookings (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_bookings_org_start ON crm.bookings (org_id, start_utc)
""")
    op.execute("""
CREATE TABLE crm.proposals (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	opportunity_id UUID, 
	docuseal_template_id INTEGER, 
	docuseal_submission_id INTEGER, 
	docuseal_slug VARCHAR(64), 
	status VARCHAR(20) NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	signed_at TIMESTAMP WITH TIME ZONE, 
	urls JSONB, 
	pricing JSONB, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(opportunity_id) REFERENCES crm.opportunities (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_proposals_contact ON crm.proposals (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_proposals_org ON crm.proposals (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_proposals_org_id ON crm.proposals (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_proposals_submission ON crm.proposals (docuseal_submission_id)
""")
    op.execute("""
CREATE TABLE crm.quotes (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	opportunity_id UUID, 
	number INTEGER NOT NULL, 
	title VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	line_items JSONB NOT NULL, 
	subtotal_cents BIGINT NOT NULL, 
	tax_cents BIGINT NOT NULL, 
	total_cents BIGINT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	valid_until DATE, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	declined_at TIMESTAMP WITH TIME ZONE, 
	docuseal_submission_id INTEGER, 
	docuseal_slug VARCHAR(64), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_quotes_org_number UNIQUE (org_id, number), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(opportunity_id) REFERENCES crm.opportunities (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_quotes_contact ON crm.quotes (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_quotes_org_id ON crm.quotes (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_quotes_org_status ON crm.quotes (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.jobs (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	quote_id UUID, 
	property_id UUID, 
	title VARCHAR(255) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	address TEXT, 
	notes TEXT, 
	recurrence JSONB, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_jobs_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(quote_id) REFERENCES crm.quotes (id) ON DELETE SET NULL, 
	FOREIGN KEY(property_id) REFERENCES crm.property (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_jobs_contact ON crm.jobs (org_id, contact_id)
""")
    op.execute("""
CREATE INDEX ix_crm_jobs_org_id ON crm.jobs (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_jobs_org_status ON crm.jobs (org_id, status)
""")
    op.execute("""
CREATE TABLE crm.quote_option (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	quote_id UUID NOT NULL, 
	label VARCHAR(20) NOT NULL, 
	line_items JSONB NOT NULL, 
	subtotal_cents BIGINT NOT NULL, 
	tax_cents BIGINT NOT NULL, 
	total_cents BIGINT NOT NULL, 
	is_recommended BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	selected_at TIMESTAMP WITH TIME ZONE, 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(quote_id) REFERENCES crm.quotes (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_quote_option_org ON crm.quote_option (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_quote_option_org_id ON crm.quote_option (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_quote_option_quote ON crm.quote_option (quote_id)
""")
    op.execute("""
CREATE TABLE crm.resource_bookings (
	id UUID NOT NULL, 
	booking_id UUID NOT NULL, 
	calendar_resource_id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(booking_id) REFERENCES crm.bookings (id) ON DELETE CASCADE, 
	FOREIGN KEY(calendar_resource_id) REFERENCES crm.calendar_resources (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_resource_bookings_booking ON crm.resource_bookings (booking_id)
""")
    op.execute("""
CREATE INDEX ix_crm_resource_bookings_res ON crm.resource_bookings (calendar_resource_id)
""")
    op.execute("""
CREATE TABLE crm.client_invoices (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	job_id UUID, 
	quote_id UUID, 
	number INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	line_items JSONB NOT NULL, 
	subtotal_cents BIGINT NOT NULL, 
	tax_cents BIGINT NOT NULL, 
	total_cents BIGINT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	application_fee_cents BIGINT, 
	stripe_invoice_id VARCHAR(255), 
	stripe_customer_id VARCHAR(255), 
	hosted_invoice_url TEXT, 
	connected_account_id VARCHAR(255), 
	sent_at TIMESTAMP WITH TIME ZONE, 
	paid_at TIMESTAMP WITH TIME ZONE, 
	refunded_at TIMESTAMP WITH TIME ZONE, 
	refunded_amount_cents BIGINT NOT NULL, 
	last_stripe_refund_id VARCHAR(255), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_client_invoices_org_number UNIQUE (org_id, number), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(contact_id) REFERENCES crm.contacts (id) ON DELETE CASCADE, 
	FOREIGN KEY(job_id) REFERENCES crm.jobs (id) ON DELETE SET NULL, 
	FOREIGN KEY(quote_id) REFERENCES crm.quotes (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_client_invoices_org_id ON crm.client_invoices (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_client_invoices_org_status ON crm.client_invoices (org_id, status)
""")
    op.execute("""
CREATE INDEX ix_crm_client_invoices_stripe ON crm.client_invoices (stripe_invoice_id)
""")
    op.execute("""
CREATE TABLE crm.job_labor_entries (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	worker_user_id UUID, 
	minutes INTEGER NOT NULL, 
	rate_cents BIGINT NOT NULL, 
	total_cents BIGINT NOT NULL, 
	supersedes_id UUID, 
	created_by_user_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_job_labor_entries_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id, job_id) REFERENCES crm.jobs (org_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id, supersedes_id) REFERENCES crm.job_labor_entries (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_job_labor_entries_job ON crm.job_labor_entries (org_id, job_id)
""")
    op.execute("""
CREATE INDEX ix_crm_job_labor_entries_org_id ON crm.job_labor_entries (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_job_labor_entries_successor ON crm.job_labor_entries (org_id, supersedes_id) WHERE supersedes_id IS NOT NULL
""")
    op.execute("""
CREATE TABLE crm.job_material_entries (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	price_book_item_id UUID, 
	description TEXT NOT NULL, 
	qty INTEGER NOT NULL, 
	unit_cost_cents BIGINT NOT NULL, 
	total_cents BIGINT NOT NULL, 
	supersedes_id UUID, 
	created_by_user_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_job_material_entries_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id, job_id) REFERENCES crm.jobs (org_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id, price_book_item_id) REFERENCES crm.price_book_items (org_id, id) ON DELETE SET NULL, 
	FOREIGN KEY(org_id, supersedes_id) REFERENCES crm.job_material_entries (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_job_material_entries_job ON crm.job_material_entries (org_id, job_id)
""")
    op.execute("""
CREATE INDEX ix_crm_job_material_entries_org_id ON crm.job_material_entries (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_job_material_entries_successor ON crm.job_material_entries (org_id, supersedes_id) WHERE supersedes_id IS NOT NULL
""")
    op.execute("""
CREATE TABLE crm.job_purchase_orders (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	vendor TEXT NOT NULL, 
	amount_cents BIGINT NOT NULL, 
	status TEXT NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE, 
	supersedes_id UUID, 
	created_by_user_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_job_purchase_orders_org_id UNIQUE (org_id, id), 
	FOREIGN KEY(org_id, job_id) REFERENCES crm.jobs (org_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(org_id, supersedes_id) REFERENCES crm.job_purchase_orders (org_id, id), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE INDEX ix_crm_job_purchase_orders_job ON crm.job_purchase_orders (org_id, job_id)
""")
    op.execute("""
CREATE INDEX ix_crm_job_purchase_orders_org_id ON crm.job_purchase_orders (org_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_crm_job_purchase_orders_successor ON crm.job_purchase_orders (org_id, supersedes_id) WHERE supersedes_id IS NOT NULL
""")
    op.execute("""
CREATE TABLE crm.job_visits (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	assigned_member_user_id UUID, 
	booking_id UUID, 
	title VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	start_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	occurrence_key VARCHAR(64), 
	notes TEXT, 
	photos JSONB, 
	checklist JSONB, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	completed_by VARCHAR(80), 
	meta JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_crm_job_visits_occurrence UNIQUE (job_id, occurrence_key), 
	FOREIGN KEY(org_id) REFERENCES crm.organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(job_id) REFERENCES crm.jobs (id) ON DELETE CASCADE, 
	FOREIGN KEY(booking_id) REFERENCES crm.bookings (id) ON DELETE SET NULL
)
""")
    op.execute("""
CREATE INDEX ix_crm_job_visits_job ON crm.job_visits (job_id)
""")
    op.execute("""
CREATE INDEX ix_crm_job_visits_member_start ON crm.job_visits (assigned_member_user_id, start_utc)
""")
    op.execute("""
CREATE INDEX ix_crm_job_visits_org_id ON crm.job_visits (org_id)
""")
    op.execute("""
CREATE INDEX ix_crm_job_visits_org_start ON crm.job_visits (org_id, start_utc)
""")
    op.execute("""
ALTER TABLE crm.organizations ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.organizations FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.organizations USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.ad_connections ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.ad_connections FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.ad_connections USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.ad_templates ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.ad_templates FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.ad_templates USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.agent_action_log ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_action_log FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_action_log USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.agent_proposals ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_proposals FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_proposals USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.audit_log ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.audit_log FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.audit_log USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.bank_transactions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.bank_transactions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.bank_transactions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.billing_profiles ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.billing_profiles FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.billing_profiles USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.billing_webhook_events ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.billing_webhook_events FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.billing_webhook_events USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.calendars ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.calendars FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.calendars USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.connector_accounts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.connector_accounts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.connector_accounts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.contacts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.contacts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.contacts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.custom_field_folders ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.custom_field_folders FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.custom_field_folders USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.custom_objects ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.custom_objects FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.custom_objects USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.custom_values ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.custom_values FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.custom_values USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.customer_acquisition_channel ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.customer_acquisition_channel FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.customer_acquisition_channel USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.customer_channel_overrides ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.customer_channel_overrides FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.customer_channel_overrides USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.device_tokens ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.device_tokens FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.device_tokens USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.email_accounts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.email_accounts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.email_accounts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_accounts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_accounts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_accounts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_acquisition_channels ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_acquisition_channels FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_acquisition_channels USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_channel_spend ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_channel_spend FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_channel_spend USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_journal_entries ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_journal_entries FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_journal_entries USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_ledger ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_ledger FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_ledger USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_month_close_events ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_month_close_events FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_month_close_events USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_month_closes ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_month_closes FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_month_closes USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_payroll_adjustments ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_payroll_adjustments FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_payroll_adjustments USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_product_business_unit_map ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_product_business_unit_map FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_product_business_unit_map USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_transaction_overrides ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_transaction_overrides FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_transaction_overrides USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.forms ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.forms FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.forms USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.funnel ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.funnel_jobs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel_jobs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel_jobs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.gbp_location_ownership ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.gbp_location_ownership FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.gbp_location_ownership USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.geo_tracked_prompts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.geo_tracked_prompts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.geo_tracked_prompts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.geo_visibility_runs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.geo_visibility_runs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.geo_visibility_runs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.intake_form_defs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.intake_form_defs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.intake_form_defs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.kb_articles ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.kb_articles FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.kb_articles USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.lost_reasons ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.lost_reasons FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.lost_reasons USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.object_associations ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.object_associations FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.object_associations USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.offer_addons ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.offer_addons FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.offer_addons USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.offer_onetime_addons ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.offer_onetime_addons FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.offer_onetime_addons USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.offers ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.offers FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.offers USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.onboarding_intake ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.onboarding_intake FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.onboarding_intake USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.payroll_comp_overrides ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.payroll_comp_overrides FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.payroll_comp_overrides USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.permission_sets ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.permission_sets FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.permission_sets USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pipelines ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pipelines FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pipelines USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.plaid_items ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.plaid_items FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.plaid_items USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_boards ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_boards FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_boards USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_labels ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_labels FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_labels USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.price_book_items ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.price_book_items FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.price_book_items USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.snapshots ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.snapshots FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.snapshots USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.social_accounts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.social_accounts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.social_accounts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.social_posts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.social_posts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.social_posts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.stripe_accounts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.stripe_accounts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.stripe_accounts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.stripe_balance_transactions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.stripe_balance_transactions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.stripe_balance_transactions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.stripe_invoices ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.stripe_invoices FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.stripe_invoices USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.stripe_subscriptions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.stripe_subscriptions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.stripe_subscriptions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.tags ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.tags FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.tags USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.team_channels ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.team_channels FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.team_channels USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.tenants ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.tenants FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.tenants USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.trigger_links ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.trigger_links FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.trigger_links USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.usage_rollups ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.usage_rollups FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.usage_rollups USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.wallets ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.wallets FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.wallets USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.ad_launches ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.ad_launches FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.ad_launches USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.agent_runs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_runs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_runs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.availability_schedules ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.availability_schedules FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.availability_schedules USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.calendar_members ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.calendar_members FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.calendar_members USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.calendar_resources ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.calendar_resources FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.calendar_resources USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.checkout_links ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.checkout_links FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.checkout_links USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.connector_revenue ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.connector_revenue FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.connector_revenue USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.connector_sync_runs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.connector_sync_runs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.connector_sync_runs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.connector_webhook_events ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.connector_webhook_events FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.connector_webhook_events USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.consent_record ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.consent_record FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.consent_record USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.conversations ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.conversations FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.conversations USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.custom_fields ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.custom_fields FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.custom_fields USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.custom_object_records ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.custom_object_records FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.custom_object_records USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.event_types ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.event_types FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.event_types USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.finance_journal_lines ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.finance_journal_lines FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.finance_journal_lines USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.form_submissions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.form_submissions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.form_submissions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.funnel_session ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel_session FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel_session USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.funnel_step ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel_step FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel_step USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.geo_query_results ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.geo_query_results FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.geo_query_results USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.kb_chunks ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.kb_chunks FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.kb_chunks USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.lead_charges ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.lead_charges FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.lead_charges USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.org_members ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.org_members FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.org_members USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_tasks ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_tasks FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_tasks USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.property ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.property FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.property USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.scheduled_actions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.scheduled_actions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.scheduled_actions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.stages ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.stages FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.stages USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.suppression_event ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.suppression_event FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.suppression_event USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.team_members ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.team_members FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.team_members USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.team_messages ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.team_messages FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.team_messages USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.trigger_link_clicks ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.trigger_link_clicks FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.trigger_link_clicks USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.wallet_ledger ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.wallet_ledger FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.wallet_ledger USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.activities ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.activities FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.activities USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.event_type_resources ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.event_type_resources FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.event_type_resources USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.calendar_resources AS owner WHERE owner.id = event_type_resources.calendar_resource_id)) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.calendar_resources AS owner WHERE owner.id = event_type_resources.calendar_resource_id))
""")
    op.execute("""
ALTER TABLE crm.funnel_event ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel_event FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel_event USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.funnel_logic_rule ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.funnel_logic_rule FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.funnel_logic_rule USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.opportunities ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.opportunities FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.opportunities USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_feedback ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_feedback FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_feedback USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_task_labels ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_task_labels FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_task_labels USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.pm_task_triage ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.pm_task_triage FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.pm_task_triage USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.team_attachments ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.team_attachments FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.team_attachments USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.team_reactions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.team_reactions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.team_reactions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.agent_actions ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_actions FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_actions USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.activities AS owner WHERE owner.id = agent_actions.activity_id)) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.activities AS owner WHERE owner.id = agent_actions.activity_id))
""")
    op.execute("""
ALTER TABLE crm.bookings ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.bookings FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.bookings USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.proposals ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.proposals FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.proposals USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.quotes ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.quotes FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.quotes USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.jobs ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.jobs FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.jobs USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.quote_option ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.quote_option FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.quote_option USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.resource_bookings ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.resource_bookings FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.resource_bookings USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.bookings AS owner WHERE owner.id = resource_bookings.booking_id)) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR EXISTS (SELECT 1 FROM crm.bookings AS owner WHERE owner.id = resource_bookings.booking_id))
""")
    op.execute("""
ALTER TABLE crm.client_invoices ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.client_invoices FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.client_invoices USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.job_labor_entries ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.job_labor_entries FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.job_labor_entries USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.job_material_entries ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.job_material_entries FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.job_material_entries USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.job_purchase_orders ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.job_purchase_orders FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.job_purchase_orders USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
ALTER TABLE crm.job_visits ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.job_visits FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.job_visits USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) WITH CHECK ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
""")
    op.execute("""
CREATE EXTENSION IF NOT EXISTS vector
""")
    op.execute("""
ALTER TABLE crm.kb_chunks ADD COLUMN embedding vector(1536)
""")
    op.execute("""
ALTER TABLE crm.scheduled_actions ADD CONSTRAINT uq_scheduled_actions_org_id UNIQUE (org_id,id)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.numbers (
            id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id               UUID NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
            number               VARCHAR(20) NOT NULL,
            role                 VARCHAR(10) NOT NULL DEFAULT 'both',
            telnyx_phone_id      VARCHAR(64),
            telnyx_connection_id VARCHAR(64),
            status               VARCHAR(20) NOT NULL DEFAULT 'active',
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_crm_numbers_number UNIQUE (number)
        )
""")
    op.execute("""
ALTER TABLE crm.numbers ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.numbers FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.numbers USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.calls (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id          UUID NOT NULL,
            location_id     VARCHAR(64) NOT NULL,
            telnyx_call_id  VARCHAR(128) NOT NULL,
            call_session_id VARCHAR(128),
            contact_id      UUID,
            to_number       VARCHAR(20),
            from_number     VARCHAR(20),
            direction       VARCHAR(10) NOT NULL DEFAULT 'outbound',
            status          VARCHAR(20) NOT NULL DEFAULT 'initiated',
            started_at      TIMESTAMPTZ,
            answered_at     TIMESTAMPTZ,
            ended_at        TIMESTAMPTZ,
            duration_sec    INTEGER,


            disposition     VARCHAR(30),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_crm_calls_telnyx_call_id UNIQUE (telnyx_call_id)
        )
""")
    op.execute("""
ALTER TABLE crm.calls ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.calls FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.calls USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.dnc (
            id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id     UUID NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
            phone      VARCHAR(20) NOT NULL,
            reason     TEXT,
            source     VARCHAR(30) NOT NULL DEFAULT 'unknown',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_crm_dnc_org_phone UNIQUE (org_id, phone)
        )
""")
    op.execute("""
ALTER TABLE crm.dnc ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.dnc FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.dnc USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.action_grants (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                   uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    domain                   text NOT NULL,
    action_class             integer NOT NULL,
    kinds                    text[] NOT NULL,
    mode                     text NOT NULL,
    scope                    jsonb NOT NULL DEFAULT '{}'::jsonb,
    daily_volume_limit       integer NULL,
    per_action_amount_cents  bigint NULL,
    aggregate_amount_cents   bigint NULL,
    rate_per_minute          integer NULL,
    expires_at               timestamptz NULL,
    policy_version           integer NOT NULL DEFAULT 1,
    required_connections     text[] NOT NULL DEFAULT '{}'::text[],
    activated_at             timestamptz NULL,
    paused_at                timestamptz NULL,
    revoked_at               timestamptz NULL,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),
    UNIQUE (org_id, id),
    UNIQUE (org_id, domain, action_class),
    CONSTRAINT ck_crm_action_grants_action_class
        CHECK (action_class BETWEEN 1 AND 6),
    CONSTRAINT ck_crm_action_grants_kinds_nonempty
        CHECK (cardinality(kinds) >= 1),
    CONSTRAINT ck_crm_action_grants_mode
        CHECK (mode IN ('off', 'draft', 'approval', 'auto')),
    CONSTRAINT ck_crm_action_grants_domain
        CHECK (domain IN (
            'organization-administration',
            'customer-relationships',
            'customer-engagement',
            'acquisition-experiences',
            
            'scheduling',
            'sales-service-delivery',
            'commercial-client-lifecycle',
            'attribution',
            'automation-assistance',
            'work-control',
            'internal-collaboration',
            'financial-operations',
            'decision-support',
            'creative-operations'
        ))
)
""")
    op.execute("""
ALTER TABLE crm.action_grants ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.action_grants FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.action_grants USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.action_grant_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    grant_id        uuid NOT NULL,
    event_type      text NOT NULL,
    from_mode       text NULL,
    to_mode         text NULL,
    authority_role  text NULL,
    actor           varchar(80) NOT NULL,
    audit_actor_id  uuid NULL,
    acting_org_id   uuid NULL,
    payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (org_id, id),
    FOREIGN KEY (org_id, grant_id) REFERENCES crm.action_grants (org_id, id)
)
""")
    op.execute("""
ALTER TABLE crm.action_grant_events ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.action_grant_events FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.action_grant_events USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.action_grant_usage (
    org_id        uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    grant_id      uuid NOT NULL,
    usage_date    date NOT NULL,
    sends_count   integer NOT NULL DEFAULT 0,
    amount_cents  bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (org_id, grant_id, usage_date),
    FOREIGN KEY (org_id, grant_id) REFERENCES crm.action_grants (org_id, id)
)
""")
    op.execute("""
ALTER TABLE crm.action_grant_usage ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.action_grant_usage FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.action_grant_usage USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.scheduled_action_receipts (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id               uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    scheduled_action_id  uuid NOT NULL,
    attempt              integer NOT NULL,
    channel              text NOT NULL,
    target_key           text,
    started_at           timestamptz NOT NULL DEFAULT now(),
    stamped_at           timestamptz,
    provider_status      text,
    provider_ref         text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_crm_scheduled_action_receipts_action
        FOREIGN KEY (org_id, scheduled_action_id)
        REFERENCES crm.scheduled_actions (org_id, id)
        ON DELETE CASCADE
)
""")
    op.execute("""
ALTER TABLE crm.scheduled_action_receipts ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.scheduled_action_receipts FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.scheduled_action_receipts USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE INDEX IF NOT EXISTS ix_crm_scheduled_action_receipts_attempt
    ON crm.scheduled_action_receipts (org_id, scheduled_action_id, attempt)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.outcome_tracking_audit (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts           timestamptz NOT NULL DEFAULT now(),
    kind         text NOT NULL,
    org_id       uuid,
    target_table text NOT NULL,
    target_id    uuid,
    field        text,
    before_value text,
    after_value  text,
    signal       text,
    meta         jsonb
)
""")
    op.execute("""
ALTER TABLE crm.outcome_tracking_audit ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.outcome_tracking_audit FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.outcome_tracking_audit USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.agent_events (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id       uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    event_type   varchar(64) NOT NULL,
    payload      jsonb NOT NULL DEFAULT '{}'::jsonb,
    dedup_key    varchar(200),
    status       varchar(16) NOT NULL DEFAULT 'pending',   
    attempts     int NOT NULL DEFAULT 0,
    claimed_at   timestamptz,
    delivered_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
)
""")
    op.execute("""
ALTER TABLE crm.agent_events ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_events FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_events USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.agent_goals (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    contact_id  uuid,
    goal        text NOT NULL,
    status      varchar(16) NOT NULL DEFAULT 'active',      
    step        int NOT NULL DEFAULT 0,
    state       jsonb NOT NULL DEFAULT '{}'::jsonb,         
    next_run_at timestamptz,
    deadline    timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
)
""")
    op.execute("""
ALTER TABLE crm.agent_goals ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.agent_goals FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.agent_goals USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS crm.playbook_episodes (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id         uuid NOT NULL REFERENCES crm.organizations(id) ON DELETE CASCADE,
    opportunity_id uuid,
    contact_id     uuid,
    outcome        varchar(16) NOT NULL,                 
    value_cents    bigint,
    service        text,
    channels       jsonb NOT NULL DEFAULT '{}'::jsonb,   
    timing         jsonb NOT NULL DEFAULT '{}'::jsonb,   
    objections     jsonb NOT NULL DEFAULT '[]'::jsonb,
    reason         text,
    summary        text NOT NULL,                         
    embedding      vector(1536),
    created_at     timestamptz NOT NULL DEFAULT now(),
    search_vector  tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(summary,''))) STORED
)
""")
    op.execute("""
ALTER TABLE crm.playbook_episodes ENABLE ROW LEVEL SECURITY
""")
    op.execute("""
ALTER TABLE crm.playbook_episodes FORCE ROW LEVEL SECURITY
""")
    op.execute("""
CREATE POLICY tenant_access ON crm.playbook_episodes USING ((current_setting('app.bypass_rls', true) = 'on' AND pg_has_role(current_user, to_regrole('crm_system_access'), 'MEMBER')) OR org_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)
""")
    op.execute("""
CREATE INDEX IF NOT EXISTS ix_crm_episode_search   ON crm.playbook_episodes USING gin(search_vector)
""")
    op.execute("""
ALTER TABLE crm.agent_events ADD COLUMN IF NOT EXISTS leased_until timestamptz
""")
    op.execute("""
ALTER TABLE crm.agent_events ADD COLUMN IF NOT EXISTS visible_at timestamptz
""")
    op.execute("""
ALTER TABLE crm.agent_events ADD COLUMN IF NOT EXISTS last_error text
""")
    op.execute("""
ALTER TABLE crm.agent_events ADD COLUMN IF NOT EXISTS attempt_history jsonb NOT NULL DEFAULT '[]'::jsonb
""")
    op.execute("""
CREATE OR REPLACE FUNCTION crm.match_kb_chunks(
            p_org_id          UUID,
            p_query_embedding vector(1536),
            p_match_count     INTEGER DEFAULT 6,
            p_min_similarity  DOUBLE PRECISION DEFAULT 0.30
        )
        RETURNS TABLE (
            chunk_id    UUID,
            article_id  UUID,
            title       TEXT,
            content     TEXT,
            similarity  DOUBLE PRECISION
        )
        LANGUAGE sql
        STABLE
        AS $$
            SELECT
                c.id AS chunk_id,
                c.article_id,
                a.title,
                c.content,
                1 - (c.embedding <=> p_query_embedding) AS similarity
            FROM crm.kb_chunks c
            JOIN crm.kb_articles a ON a.id = c.article_id
            WHERE c.org_id = p_org_id
              AND a.status = 'active'
              AND c.embedding IS NOT NULL
              AND (1 - (c.embedding <=> p_query_embedding)) >= p_min_similarity
            ORDER BY c.embedding <=> p_query_embedding
            LIMIT GREATEST(1, LEAST(COALESCE(p_match_count, 6), 25))
        $$
""")
    op.execute("""
CREATE OR REPLACE FUNCTION crm.match_playbook_episodes(
    p_org_id uuid, query_embedding vector(1536), match_count int DEFAULT 5
) RETURNS TABLE (id uuid, outcome varchar, summary text, reason text, similarity float)
LANGUAGE sql STABLE AS $$
  SELECT e.id, e.outcome, e.summary, e.reason,
         1 - (e.embedding <=> query_embedding) AS similarity
  FROM crm.playbook_episodes e
  WHERE e.org_id = p_org_id AND e.embedding IS NOT NULL
  ORDER BY e.embedding <=> query_embedding
  LIMIT match_count;
$$
""")
    op.execute("""
CREATE OR REPLACE FUNCTION crm.suppression_hits(
    p_org uuid,
    p_phone text,
    p_email text
)
RETURNS TABLE(store text, matched text)
LANGUAGE sql STABLE
SET search_path = crm, public
AS $fn$
WITH ident AS (
    SELECT
        
        
        NULLIF(right(regexp_replace(COALESCE(p_phone, ''), '[^0-9]', '', 'g'), 10), '')
            AS phone10,
        lower(NULLIF(COALESCE(p_email, ''), '')) AS email
),
link AS (
    SELECT
        i.phone10,
        i.email,
        
        
        (SELECT c.email
           FROM crm.contacts c
          WHERE c.org_id = p_org
            AND i.phone10 IS NOT NULL
            AND right(regexp_replace(COALESCE(c.phone, ''), '[^0-9]', '', 'g'), 10) = i.phone10
          ORDER BY c.created_at
          LIMIT 1) AS linked_email,
        (SELECT c.phone
           FROM crm.contacts c
          WHERE c.org_id = p_org
            AND i.email IS NOT NULL
            AND lower(c.email) = i.email
          ORDER BY c.created_at
          LIMIT 1) AS linked_phone
    FROM ident i
),
phone_cands AS (
    SELECT link.phone10 AS p10 FROM link WHERE link.phone10 IS NOT NULL
    UNION
    SELECT right(regexp_replace(link.linked_phone, '[^0-9]', '', 'g'), 10)
      FROM link
     WHERE NULLIF(regexp_replace(COALESCE(link.linked_phone, ''), '[^0-9]', '', 'g'), '') IS NOT NULL
),
email_cands AS (
    SELECT link.email AS em FROM link WHERE link.email IS NOT NULL
    UNION
    SELECT lower(link.linked_email) FROM link WHERE link.linked_email IS NOT NULL
),
dnc_hits AS (
    SELECT 'dnc'::text AS store, d.phone AS matched
      FROM crm.dnc d
      JOIN phone_cands pc
        ON d.org_id = p_org
       AND right(regexp_replace(d.phone, '[^0-9]', '', 'g'), 10) = pc.p10
),
email_hits AS (
    SELECT 'email'::text AS store, e.value AS matched
      FROM crm.organizations o
      CROSS JOIN LATERAL jsonb_array_elements_text(
          CASE WHEN jsonb_typeof(o.settings -> 'email_suppression') = 'array'
               THEN o.settings -> 'email_suppression'
               ELSE '[]'::jsonb END
      ) AS e(value)
      JOIN email_cands ec ON lower(e.value) = ec.em
     WHERE o.id = p_org
),
contact_hits AS (
    
    
    
    
    SELECT 'contact'::text AS store, c.phone AS matched
      FROM ident i
      JOIN crm.contacts c
        ON c.org_id = p_org
       AND c.dnc IS TRUE
       AND i.phone10 IS NOT NULL
       AND right(regexp_replace(COALESCE(c.phone, ''), '[^0-9]', '', 'g'), 10) = i.phone10
    UNION ALL
    SELECT 'contact'::text AS store, c.email AS matched
      FROM ident i
      JOIN crm.contacts c
        ON c.org_id = p_org
       AND c.dnc IS TRUE
       AND i.email IS NOT NULL
       AND lower(c.email) = i.email
)
SELECT store, matched FROM dnc_hits
UNION ALL
SELECT store, matched FROM email_hits
UNION ALL
SELECT store, matched FROM contact_hits
$fn$
""")


def downgrade():
    op.execute("""
DROP FUNCTION crm.match_playbook_episodes(uuid,vector,integer)
""")
    op.execute("""
DROP FUNCTION crm.match_kb_chunks(uuid,vector,integer,double precision)
""")
    op.execute("""
DROP FUNCTION crm.suppression_hits(uuid,text,text)
""")
    op.drop_table("playbook_episodes", schema="crm")
    op.drop_table("agent_goals", schema="crm")
    op.drop_table("agent_events", schema="crm")
    op.drop_table("outcome_tracking_audit", schema="crm")
    op.drop_table("scheduled_action_receipts", schema="crm")
    op.drop_table("action_grant_usage", schema="crm")
    op.drop_table("action_grant_events", schema="crm")
    op.drop_table("action_grants", schema="crm")
    op.drop_table("dnc", schema="crm")
    op.drop_table("calls", schema="crm")
    op.drop_table("numbers", schema="crm")
    op.drop_table("job_visits", schema="crm")
    op.drop_table("job_purchase_orders", schema="crm")
    op.drop_table("job_material_entries", schema="crm")
    op.drop_table("job_labor_entries", schema="crm")
    op.drop_table("client_invoices", schema="crm")
    op.drop_table("resource_bookings", schema="crm")
    op.drop_table("quote_option", schema="crm")
    op.drop_table("jobs", schema="crm")
    op.drop_table("quotes", schema="crm")
    op.drop_table("proposals", schema="crm")
    op.drop_table("bookings", schema="crm")
    op.drop_table("agent_actions", schema="crm")
    op.drop_table("team_reactions", schema="crm")
    op.drop_table("team_attachments", schema="crm")
    op.drop_table("pm_task_triage", schema="crm")
    op.drop_table("pm_task_labels", schema="crm")
    op.drop_table("pm_feedback", schema="crm")
    op.drop_table("opportunities", schema="crm")
    op.drop_table("funnel_logic_rule", schema="crm")
    op.drop_table("funnel_event", schema="crm")
    op.drop_table("event_type_resources", schema="crm")
    op.drop_table("activities", schema="crm")
    op.drop_table("wallet_ledger", schema="crm")
    op.drop_table("trigger_link_clicks", schema="crm")
    op.drop_table("team_messages", schema="crm")
    op.drop_table("team_members", schema="crm")
    op.drop_table("suppression_event", schema="crm")
    op.drop_table("stages", schema="crm")
    op.drop_table("scheduled_actions", schema="crm")
    op.drop_table("property", schema="crm")
    op.drop_table("pm_tasks", schema="crm")
    op.drop_table("org_members", schema="crm")
    op.drop_table("lead_charges", schema="crm")
    op.drop_table("kb_chunks", schema="crm")
    op.drop_table("geo_query_results", schema="crm")
    op.drop_table("funnel_step", schema="crm")
    op.drop_table("funnel_session", schema="crm")
    op.drop_table("form_submissions", schema="crm")
    op.drop_table("finance_journal_lines", schema="crm")
    op.drop_table("event_types", schema="crm")
    op.drop_table("custom_object_records", schema="crm")
    op.drop_table("custom_fields", schema="crm")
    op.drop_table("conversations", schema="crm")
    op.drop_table("consent_record", schema="crm")
    op.drop_table("connector_webhook_events", schema="crm")
    op.drop_table("connector_sync_runs", schema="crm")
    op.drop_table("connector_revenue", schema="crm")
    op.drop_table("checkout_links", schema="crm")
    op.drop_table("calendar_resources", schema="crm")
    op.drop_table("calendar_members", schema="crm")
    op.drop_table("availability_schedules", schema="crm")
    op.drop_table("agent_runs", schema="crm")
    op.drop_table("ad_launches", schema="crm")
    op.drop_table("wallets", schema="crm")
    op.drop_table("usage_rollups", schema="crm")
    op.drop_table("trigger_links", schema="crm")
    op.drop_table("tenants", schema="crm")
    op.drop_table("team_channels", schema="crm")
    op.drop_table("tags", schema="crm")
    op.drop_table("stripe_subscriptions", schema="crm")
    op.drop_table("stripe_invoices", schema="crm")
    op.drop_table("stripe_balance_transactions", schema="crm")
    op.drop_table("stripe_accounts", schema="crm")
    op.drop_table("social_posts", schema="crm")
    op.drop_table("social_accounts", schema="crm")
    op.drop_table("snapshots", schema="crm")
    op.drop_table("price_book_items", schema="crm")
    op.drop_table("pm_labels", schema="crm")
    op.drop_table("pm_boards", schema="crm")
    op.drop_table("plaid_items", schema="crm")
    op.drop_table("pipelines", schema="crm")
    op.drop_table("permission_sets", schema="crm")
    op.drop_table("payroll_comp_overrides", schema="crm")
    op.drop_table("onboarding_intake", schema="crm")
    op.drop_table("offers", schema="crm")
    op.drop_table("offer_onetime_addons", schema="crm")
    op.drop_table("offer_addons", schema="crm")
    op.drop_table("object_associations", schema="crm")
    op.drop_table("lost_reasons", schema="crm")
    op.drop_table("kb_articles", schema="crm")
    op.drop_table("intake_form_defs", schema="crm")
    op.drop_table("geo_visibility_runs", schema="crm")
    op.drop_table("geo_tracked_prompts", schema="crm")
    op.drop_table("gbp_location_ownership", schema="crm")
    op.drop_table("funnel_jobs", schema="crm")
    op.drop_table("funnel", schema="crm")
    op.drop_table("forms", schema="crm")
    op.drop_table("finance_transaction_overrides", schema="crm")
    op.drop_table("finance_product_business_unit_map", schema="crm")
    op.drop_table("finance_payroll_adjustments", schema="crm")
    op.drop_table("finance_month_closes", schema="crm")
    op.drop_table("finance_month_close_events", schema="crm")
    op.drop_table("finance_ledger", schema="crm")
    op.drop_table("finance_journal_entries", schema="crm")
    op.drop_table("finance_channel_spend", schema="crm")
    op.drop_table("finance_acquisition_channels", schema="crm")
    op.drop_table("finance_accounts", schema="crm")
    op.drop_table("email_accounts", schema="crm")
    op.drop_table("device_tokens", schema="crm")
    op.drop_table("customer_channel_overrides", schema="crm")
    op.drop_table("customer_acquisition_channel", schema="crm")
    op.drop_table("custom_values", schema="crm")
    op.drop_table("custom_objects", schema="crm")
    op.drop_table("custom_field_folders", schema="crm")
    op.drop_table("contacts", schema="crm")
    op.drop_table("connector_accounts", schema="crm")
    op.drop_table("calendars", schema="crm")
    op.drop_table("billing_webhook_events", schema="crm")
    op.drop_table("billing_profiles", schema="crm")
    op.drop_table("bank_transactions", schema="crm")
    op.drop_table("audit_log", schema="crm")
    op.drop_table("agent_proposals", schema="crm")
    op.drop_table("agent_action_log", schema="crm")
    op.drop_table("ad_templates", schema="crm")
    op.drop_table("ad_connections", schema="crm")
    op.drop_table("user_prefs", schema="crm")
    op.drop_table("principals", schema="crm")
    op.drop_table("organizations", schema="crm")
    op.execute("DROP SCHEMA crm")
