from __future__ import annotations
import logging
from typing import Any
from src.core.database import get_db_context
from src.services.team_chat import TEAM_CHAT_ORG_ID, post_message

log = logging.getLogger(__name__)
_DEFAULT_CHANNEL = "ops-alerts"
_NOTIFIER = "crm-notifier"


async def notify_team(
    *,
    channel: str | None = None,
    text: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
    username: str | None = None,
    org_id: Any = None,
) -> None:
    name = (channel or _DEFAULT_CHANNEL).strip() or _DEFAULT_CHANNEL
    org = org_id or TEAM_CHAT_ORG_ID
    try:
        async with get_db_context(rls_org_id=org) as db:
            await post_message(
                db,
                org_id=org,
                channel=name,
                author=_NOTIFIER,
                author_name=username or _NOTIFIER,
                body=text,
                attachments=attachments or [],
                meta={"source": "alert_mirror"},
            )
    except Exception as exc:
        log.warning("team_chat.notify_failed code=chat_write type=%s", type(exc).__name__)
