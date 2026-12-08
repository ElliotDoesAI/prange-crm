from __future__ import annotations
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings

log = logging.getLogger(__name__)


async def post_agent_notice(
    db: AsyncSession,
    *,
    org_id: UUID,
    channel: str,
    author: str,
    author_name: str,
    body: str | None,
    meta: dict[str, Any],
    thread_root_id: UUID | None = None,
    proposal_card: Callable[[], dict] | None = None,
) -> UUID | None:
    if not settings.agent_team_chat_enabled:
        return None
    try:
        from src.services.team_chat import ensure_channel, post_message

        async with db.begin_nested():
            target = channel
            if proposal_card is not None:
                target = await ensure_channel(
                    db,
                    org_id,
                    channel,
                    display_name="AI Proposals",
                    description="Watch-only agent proposals awaiting approval",
                    purpose="ai_proposals",
                )
            message = await post_message(
                db,
                org_id=org_id,
                channel=target,
                author=author,
                author_name=author_name,
                body=body,
                attachments=[proposal_card()] if proposal_card else None,
                thread_root_id=thread_root_id,
                meta=meta,
            )
            return message.id
    except Exception:
        log.warning("agent.chat_notice_failed org=%s", org_id)
        return None
