import hmac
from enum import StrEnum
from ipaddress import IPv4Network, IPv6Network
from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class CallerClass(StrEnum):
    INTEGRATION_HOOK = "integration_hook"
    TEAM_BOT = "team_bot"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )
    media_bucket: str = ""
    chat_bucket: str = ""
    bank_discount_percent: int = Field(default=0, ge=0, le=100)
    annual_price_multiplier: int = Field(default=12, ge=1, le=12)
    prepayment_extension_days: int = Field(default=0, ge=0, le=365)
    calcom_base_url: str = ""
    calcom_username: str = ""
    calcom_event_types: dict[str, dict[str, int]] = {}
    app_name: str = "CRM"
    trusted_proxies: list[IPv4Network | IPv6Network] = []
    cors_origins: list[str] = []
    app_env: Literal["development", "staging", "production"] = "production"

    @property
    def environment(self) -> str:
        return self.app_env

    debug: bool = Field(default=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("log_level", mode="before")
    @classmethod
    def canonical_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    build_commit_sha: str = Field(default="unknown")
    expected_build_commit_sha: str = Field(default="unknown")
    team_attachment_retention_days: int = Field(default=180, ge=1)
    team_attachment_orphan_retention_days: int = Field(default=30, ge=1)
    team_attachment_legacy_grace_days: int = Field(default=90, ge=0)
    team_attachment_sweeps_enabled: bool = Field(default=False)
    team_attachment_expiry_cap: int = Field(default=500, ge=1)
    team_attachment_sweep_cap: int = Field(default=2000, ge=1)
    org_purge_grace_days: int = Field(default=30, ge=1)
    dispatch_geocoder_url: str = ""
    database_url: str = Field(default="", repr=False)
    db_pool_size: int = Field(default=5, ge=1, le=20)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    db_pool_timeout: int = Field(default=30, ge=5, le=120)
    redis_url: str = Field(default="", repr=False)
    supabase_url: str = ""
    supabase_jwt_secret: str = Field(default="", repr=False)
    supabase_service_role_key: str = Field(default="", repr=False)
    supabase_anon_key: str = Field(default="", repr=False)
    bridge_crm_shared_secret: str = Field(default="", repr=False)
    integrations_webhook_secret: str = Field(default="", repr=False)
    telephony_base_url: str = ""
    telephony_shared_secret: str = Field(default="", repr=False)
    google_oauth_client_id: str = Field(default="")
    google_oauth_client_secret: str = Field(default="", repr=False)
    secrets_encryption_keys: str = Field(default="", repr=False)
    google_calendar_oauth_client_id: str = Field(default="")
    google_calendar_oauth_client_secret: str = Field(default="", repr=False)
    public_base_url: str = ""
    trigger_links_base_url: str = ""
    calcom_webhook_secret: str = Field(default="", repr=False)
    calcom_default_location_id: str = Field(default="")
    stripe_secret_key: str = Field(default="", repr=False)
    stripe_webhook_secret: str = Field(default="", repr=False)
    stripe_sandbox_secret_key: str = Field(default="", repr=False)
    stripe_connect_live: bool = Field(default=False)
    stripe_connect_live_secret_key: str = Field(default="", repr=False)
    llm_provider: Literal["openrouter", "azure", "gemini"] = Field(default="openrouter")
    openrouter_api_key: str = Field(default="", repr=False)
    azure_openai_api_key: str = Field(default="", repr=False)
    azure_openai_base_url: str = ""
    azure_openai_model: str = Field(default="openai/gpt-4.1")
    gemini_api_key: str = Field(default="", repr=False)
    gemini_default_model: str = Field(default="gemini-2.5-pro")
    kb_embedding_provider: Literal["none", "azure", "gemini"] = Field(default="none")
    kb_azure_embedding_deployment: str = Field(default="")
    kb_gemini_embedding_model: str = Field(default="gemini-embedding-001")
    tavily_api_key: str = Field(default="", repr=False)
    gbp_refresh_token: str = Field(default="", repr=False)
    app_base_url: str = ""
    agent_team_chat_enabled: bool = Field(default=False)
    team_bot_secret: str = Field(default="", repr=False)
    vapid_public_key: str = Field(default="", repr=False)
    vapid_private_key: str = Field(default="", repr=False)
    vapid_subject: str = ""
    checkout_landing_path: str = Field(
        default="", pattern="^(?:|/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]*)$"
    )

    @property
    def checkout_landing_url(self) -> str:
        base = (self.app_base_url or "https://example.com").rstrip("/")
        return base + (self.checkout_landing_path or "/dashboard/get-started")

    checkout_public_base_url: str = ""
    docuseal_base_url: str = ""
    docuseal_api_key: str = Field(default="", repr=False)
    docuseal_webhook_secret: str = Field(default="", repr=False)
    docuseal_archive_bucket: str = ""
    docuseal_master_template_id: int = Field(default=0)
    jobber_client_secret: str = Field(default="", repr=False)
    jobber_webhook_secret: str = Field(default="", repr=False)
    intuit_client_id: str = Field(default="")
    intuit_client_secret: str = Field(default="", repr=False)
    intuit_environment: str = Field(default="sandbox")
    intuit_redirect_uri: str = Field(default="")
    google_ads_developer_token: str = Field(default="", repr=False)
    google_ads_client_id: str = Field(default="")
    google_ads_client_secret: str = Field(default="", repr=False)
    google_ads_refresh_token: str = Field(default="", repr=False)
    google_ads_login_customer_id: str = Field(default="")
    google_ads_oauth_client_id: str = Field(default="")
    google_ads_oauth_client_secret: str = Field(default="", repr=False)
    google_ads_redirect_uri: str = Field(default="")
    postiz_api_url: str = ""
    postiz_api_key: str = Field(default="", repr=False)
    meta_app_id: str = Field(default="")
    meta_app_secret: str = Field(default="", repr=False)
    meta_ads_redirect_uri: str = Field(default="")
    db_nullpool: bool = Field(default=False)
    sentry_dsn: str = Field(default="", repr=False)
    sentry_webhook_token: str = Field(default="", repr=False)
    sentry_webhook_token_previous: str = Field(default="", repr=False)
    onboarding_funnel_build_enabled: bool = Field(default=False)
    funnel_preview_token_secret: str = Field(default="", repr=False)
    funnel_host_bases: str = Field(default="")

    def verify_caller_secret(self, caller: CallerClass, provided: str | None) -> bool:
        if caller is CallerClass.INTEGRATION_HOOK:
            expected = self.integrations_webhook_secret or ""
        elif caller is CallerClass.TEAM_BOT:
            expected = self.team_bot_secret or ""
        else:
            return False
        if not expected or provided is None:
            return False
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


settings = Settings()
