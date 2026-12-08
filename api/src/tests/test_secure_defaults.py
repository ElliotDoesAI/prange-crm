from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from src.core import rate_limit
from src.core.config import Settings, settings
from src.core.crypto import SecretsUnavailable, assert_secrets_encryption_ready
from src.routes.webhooks_integrations import BridgeCallEvent
from src.services.ads.meta_launch import MetaLaunchError, launch_meta
from src.services.onboarding_brief import _grounding_facts


def test_production_default_and_staging_key_check(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    assert Settings().app_env == "production"
    monkeypatch.setattr(settings, "app_env", "staging")
    monkeypatch.setattr(settings, "secrets_encryption_keys", "")
    with pytest.raises(SecretsUnavailable):
        assert_secrets_encryption_ready()


@pytest.mark.asyncio
async def test_rate_limit_storage_is_required():
    assert await rate_limit.check_rate_limit("test", limit=1, window_seconds=60, redis_url="") == (
        False,
        60,
    )
    with patch.object(rate_limit, "_client", side_effect=OSError):
        assert await rate_limit.check_rate_limit(
            "test", limit=1, window_seconds=60, redis_url="redis://example.com"
        ) == (False, 60)


def test_client_address_uses_configured_proxies(monkeypatch):
    from ipaddress import ip_network

    monkeypatch.setattr(settings, "trusted_proxies", [ip_network("10.0.0.2/32")])
    assert rate_limit.client_ip("10.0.0.1", "192.0.2.1") == "10.0.0.1"
    assert rate_limit.client_ip("10.0.0.2", "192.0.2.1") == "192.0.2.1"


def test_call_event_requires_direction_and_discards_call_content():
    fields = dict(location_id="site", call_control_id="id", event="ended")
    with pytest.raises(ValidationError):
        BridgeCallEvent(**fields)
    event = BridgeCallEvent(
        **fields, direction="inbound", transcript="private", ai_summary="private"
    )
    assert "private" not in event.model_dump().values()


def test_private_intake_fields_are_excluded_from_prompt():
    private = dict(
        ein="private", businessEmail="private", addressStreet="private", businessPhone="private"
    )
    prompt = _grounding_facts({**private, "nested": [private], "services": "repairs"})
    assert "private" not in prompt
    assert "repairs" in prompt


@pytest.mark.asyncio
async def test_meta_budget_required_before_provider_call():
    connection = SimpleNamespace(access_token="fixture", ad_account_id="account", page_id="page")
    with patch("src.services.ads.meta_launch._graph_post", new_callable=AsyncMock) as post:
        with pytest.raises(MetaLaunchError, match="daily_budget_cents"):
            await launch_meta(connection=connection, rendered={}, answers={}, name="Example")
        post.assert_not_awaited()


@pytest.mark.asyncio
async def test_google_budget_required_before_provider_call():
    from src.services.ads.google_launch import GoogleLaunchError, launch_google

    connection = SimpleNamespace(customer_id="123-456-7890")
    poster = AsyncMock()
    with patch("src.services.ads.google_launch.is_configured", return_value=True), patch(
        "src.services.ads.google_launch._refresh_access_token", new_callable=AsyncMock, return_value="fixture"
    ):
        with pytest.raises(GoogleLaunchError, match="daily_budget_cents"):
            await launch_google(connection=connection, rendered={}, answers={}, name="Example", poster=poster)
    poster.assert_not_awaited()
