from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import func as sa_func
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.team import TeamChannel, TeamMember, TeamMessage, TeamReaction
from src.services._errors import Forbidden, InvalidInput, NotFound
from src.services.team_chat import (
    BOT_NAME,
    BOT_PRINCIPAL,
    TEAM_CHAT_ORG_ID,
    ensure_channel,
    get_channel_by_id,
    post_message,
    serialize_message,
)

try:
    from src.services.collaboration._team_access import channel_is_gated, visible_channel_clause
except ImportError:

    def channel_is_gated(channel: TeamChannel) -> bool:
        return bool(channel.is_private) or channel.kind == "dm"

    def visible_channel_clause(principal: str, org_id: uuid.UUID):
        gated = or_(TeamChannel.is_private.is_(True), TeamChannel.kind == "dm")
        member = (
            select(TeamMember.id)
            .where(
                TeamMember.channel_id == TeamChannel.id,
                TeamMember.principal == principal,
                TeamMember.org_id == org_id,
            )
            .exists()
        )
        return or_(~gated, member)


_NOTIFIER = "crm-notifier"


def extract_hook_text(payload: Any) -> str:
    if payload is None:
        return ""
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, dict):
        for key in ("text", "message", "msg", "content", "body"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                base = value.strip()
                break
        else:
            base = ""
        mon = payload.get("monitor") or {}
        hb = payload.get("heartbeat") or {}
        if not base and isinstance(mon, dict) and mon.get("name"):
            st = hb.get("status") if isinstance(hb, dict) else None
            status_txt = "🔴 DOWN" if st == 0 else "✅ UP" if st == 1 else ""
            base = f"{status_txt} {mon.get('name')}".strip()
        if not base and payload.get("type") and isinstance(payload.get("data"), dict):
            base = f"Stripe event: {payload.get('type')}"
        return base or ""
    return str(payload)[:500]


class TeamBotHooks:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _refuse_gated_without_bot(
        self, channel: TeamChannel, org_id: uuid.UUID, *, missing: str
    ) -> None:
        if not channel_is_gated(channel):
            return
        row = (
            await self.db.execute(
                select(TeamMember.id).where(
                    TeamMember.channel_id == channel.id,
                    TeamMember.principal == BOT_PRINCIPAL,
                    TeamMember.org_id == org_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound(missing)

    async def firehose(self, *, org_id: uuid.UUID, after_seq: int, limit: int) -> dict[str, Any]:
        rows = (
            await self.db.execute(
                select(TeamMessage, TeamChannel)
                .join(TeamChannel, TeamChannel.id == TeamMessage.channel_id)
                .where(
                    TeamMessage.org_id == org_id,
                    TeamMessage.seq > after_seq,
                    TeamMessage.author != BOT_PRINCIPAL,
                    TeamMessage.deleted_at.is_(None),
                    visible_channel_clause(BOT_PRINCIPAL, org_id),
                )
                .order_by(TeamMessage.seq.asc())
                .limit(limit)
            )
        ).all()
        out = []
        max_seq = after_seq
        for msg, ch in rows:
            max_seq = max(max_seq, msg.seq)
            payload = serialize_message(msg)
            payload["channel_name"] = ch.name
            payload["channel_kind"] = ch.kind
            payload["bot_mentioned"] = BOT_PRINCIPAL in (msg.mentions or [])
            out.append(payload)
        return {"messages": out, "max_seq": max_seq}

    async def post(
        self,
        *,
        org_id: uuid.UUID,
        channel_id: uuid.UUID | None,
        channel: str | None,
        body: str,
        thread_root_id: uuid.UUID | None,
        author_name: str | None,
        meta: dict | None,
    ) -> dict[str, Any]:
        if channel_id is not None:
            ch = await get_channel_by_id(self.db, org_id, channel_id)
            if ch is None:
                raise NotFound("channel not found")
        elif channel:
            ch = await ensure_channel(self.db, org_id, channel)
        else:
            raise InvalidInput("channel_id or channel required")
        await self._refuse_gated_without_bot(ch, org_id, missing="channel not found")
        msg = await post_message(
            self.db,
            org_id=org_id,
            channel=ch,
            author=BOT_PRINCIPAL,
            author_name=author_name or BOT_NAME,
            body=body,
            thread_root_id=thread_root_id,
            meta=meta or {},
        )
        try:
            from src.services.team_notify import fanout_message

            ch_obj = await get_channel_by_id(self.db, org_id, msg.channel_id)
            if ch_obj is not None:
                await fanout_message(self.db, org_id=org_id, channel=ch_obj, msg=msg)
        except Exception:
            pass
        return serialize_message(msg)

    async def edit(self, message_id: uuid.UUID, body: str, *, org_id: uuid.UUID) -> dict[str, Any]:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == org_id
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        if msg.author != BOT_PRINCIPAL:
            raise Forbidden("bot can only edit its own messages")
        msg.body = body
        msg.edited_at = sa_func.now()
        await self.db.flush()
        await self.db.refresh(msg)
        return serialize_message(msg)

    async def react(
        self, *, org_id: uuid.UUID, message_id: uuid.UUID, emoji: str
    ) -> dict[str, Any]:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == org_id
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        ch = await get_channel_by_id(self.db, org_id, msg.channel_id)
        if ch is None:
            raise NotFound("message not found")
        await self._refuse_gated_without_bot(ch, org_id, missing="message not found")
        existing = (
            await self.db.execute(
                select(TeamReaction).where(
                    TeamReaction.message_id == message_id,
                    TeamReaction.principal == BOT_PRINCIPAL,
                    TeamReaction.emoji == emoji,
                    TeamReaction.org_id == org_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.db.add(
                TeamReaction(
                    org_id=org_id, message_id=message_id, principal=BOT_PRINCIPAL, emoji=emoji
                )
            )
            await self.db.flush()
        return {"ok": True}

    async def incoming_hook(self, *, channel: str, text: str, source: str | None) -> dict[str, Any]:
        if not text:
            raise InvalidInput("no message text could be extracted from the payload")
        msg = await post_message(
            self.db,
            org_id=TEAM_CHAT_ORG_ID,
            channel=(channel or "ops-alerts").strip().lower(),
            author=_NOTIFIER,
            author_name=source or _NOTIFIER,
            body=text[:3500],
            meta={"source": "external_hook", "via": source or "hook"},
        )
        return {"ok": True, "id": str(msg.id), "channel": channel}
