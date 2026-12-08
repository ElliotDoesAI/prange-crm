import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from src.core.models.marketing import TriggerLinkClick
from src.services import trigger_links


def test_click_counts_are_anonymous(monkeypatch):
    link = SimpleNamespace(id=uuid4(), org_id=uuid4(), code="example", name="Example",
                           slug="example", destination_url="https://example.com/")
    db = AsyncMock()
    db.add = Mock()
    event = AsyncMock()
    monkeypatch.setattr(trigger_links, "emit_event", event)
    asyncio.run(trigger_links.record_click(db, link))
    click = db.add.call_args.args[0]
    assert set(TriggerLinkClick.__table__.columns.keys()) == {
        "id", "trigger_link_id", "org_id", "created_at"
    }
    assert click.trigger_link_id == link.id and click.org_id == link.org_id
    assert set(event.await_args.kwargs["data"]) == {
        "trigger_link_id", "link_slug", "link_name", "destination_url", "click_id"
    }
    assert "?" not in trigger_links.wrapped_url(link)
