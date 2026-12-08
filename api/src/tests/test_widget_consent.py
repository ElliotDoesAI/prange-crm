import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.routes.public_chat import ChatMessageIn, post_message


@pytest.mark.asyncio
async def test_phone_without_checkbox_stops_before_ingest():
    body = ChatMessageIn(key="widget", message="Hello", phone="+12025550123")
    resolved = (SimpleNamespace(), {"require_phone": True})
    with (
        patch(
            "src.routes.public_chat.chat_widget.resolve_enabled_widget",
            AsyncMock(return_value=resolved),
        ),
        patch(
            "src.routes.public_chat.chat_widget.ingest_chat_message", new_callable=AsyncMock
        ) as ingest,
    ):
        response = await post_message(body, AsyncMock())
    assert response.status_code == 422
    assert json.loads(response.body)["ok"] is False
    ingest.assert_not_awaited()


def test_widget_wording_identifies_the_sender_and_has_a_neutral_fallback():
    from src.services.chat_widget import public_widget_config

    assert (
        "from Example Services about my request"
        in public_widget_config({"business_name": "Example Services"})["sms_consent_text"]
    )
    assert "from this business about my request" in public_widget_config({})["sms_consent_text"]


@pytest.mark.asyncio
async def test_changed_sender_requires_fresh_consent():
    body = ChatMessageIn(
        key="widget",
        message="Hello",
        phone="+12025550123",
        sms_consent=True,
        sms_consent_text="Previous sender",
    )
    with patch(
        "src.routes.public_chat.chat_widget.resolve_enabled_widget",
        AsyncMock(return_value=(SimpleNamespace(), {"business_name": "Example Services"})),
    ):
        response = await post_message(body, AsyncMock())
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_checked_widget_posts_the_displayed_consent():
    from uuid import uuid4
    from src.services.chat_widget import widget_consent_text

    cfg = {"business_name": "Example Services"}
    org = SimpleNamespace(id=uuid4())
    body = ChatMessageIn(
        key="widget",
        message="Hello",
        phone="+12025550123",
        sms_consent=True,
        sms_consent_text=widget_consent_text(cfg),
    )
    with (
        patch(
            "src.routes.public_chat.chat_widget.resolve_enabled_widget",
            AsyncMock(return_value=(org, cfg)),
        ),
        patch("src.routes.public_chat.clear_bypass_and_set_org", AsyncMock()),
        patch(
            "src.routes.public_chat.chat_widget.ingest_chat_message", AsyncMock(return_value={})
        ) as ingest,
    ):
        response = await post_message(body, AsyncMock())
    assert response.status_code == 200
    assert ingest.await_args.kwargs["sms_consent"] is True
