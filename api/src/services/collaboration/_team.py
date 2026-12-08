from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import OrgMember
from src.core.models.team import TeamAttachment, TeamChannel, TeamMember, TeamMessage, TeamReaction
from src.core.permissions import audit
from src.integrations import storage
from src.services import content_sniff
from src.services._errors import BadRequest, Conflict, Forbidden, InvalidInput, NotFound
from src.services.collaboration._team_access import (
    channel_is_gated,
    member_exists_clause,
    visible_channel_clause,
)
from src.services.team_chat import (
    BOT_NAME,
    BOT_PRINCIPAL,
    ensure_dm_channel,
    get_channel_by_id,
    parse_mentions,
    post_message,
    principal_user_id,
    resolve_mentions,
    resolve_user_identities,
    serialize_channel,
    serialize_message,
)
from src.services.team_notify import fanout_message
from src.services.timeline import record as record_activity


class TeamWorkflows:
    def __init__(self, db: AsyncSession, team_org: uuid.UUID) -> None:
        self.db = db
        self.team_org = team_org

    async def _require_channel_access(
        self, channel: TeamChannel, principal: str, *, missing: str = "channel not found"
    ) -> None:
        if not channel_is_gated(channel):
            return
        present = (
            await self.db.execute(
                select(member_exists_clause(channel.id, principal, self.team_org))
            )
        ).scalar()
        if not present:
            raise NotFound(missing)

    async def list_channels(self, *, include_archived: bool, principal: str) -> dict[str, Any]:
        stmt = select(TeamChannel).where(
            TeamChannel.org_id == self.team_org,
            TeamChannel.kind != "dm",
            visible_channel_clause(principal, self.team_org),
        )
        if not include_archived:
            stmt = stmt.where(TeamChannel.is_archived.is_(False))
        stmt = stmt.order_by(TeamChannel.sort_order.asc(), TeamChannel.name.asc())
        channels = (await self.db.execute(stmt)).scalars().all()
        unread_rows = (
            await self.db.execute(
                text(
                    "\n                    SELECT m.channel_id, count(*) AS n\n                    FROM crm.team_messages m\n                    LEFT JOIN crm.team_members tm\n                      ON tm.channel_id = m.channel_id AND tm.principal = :me\n                    WHERE m.org_id = :org\n                      AND m.deleted_at IS NULL\n                      AND m.author <> :me\n                      AND m.seq > COALESCE(tm.last_read_seq, 0)\n                    GROUP BY m.channel_id\n                    "
                ),
                {"me": principal, "org": str(self.team_org)},
            )
        ).all()
        unread = {str(cid): int(n) for cid, n in unread_rows}
        return {
            "channels": [serialize_channel(ch, unread=unread.get(str(ch.id), 0)) for ch in channels]
        }

    async def create_channel(
        self,
        *,
        name: str,
        display_name: str | None,
        description: str | None,
        is_private: bool,
        principal: str,
    ) -> dict[str, Any]:
        slug = name.strip().lower().replace(" ", "-")
        existing = (
            await self.db.execute(
                select(TeamChannel).where(
                    TeamChannel.org_id == self.team_org, TeamChannel.name == slug
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise Conflict("a channel with that name already exists")
        ch = TeamChannel(
            org_id=self.team_org,
            name=slug,
            display_name=display_name or name.strip(),
            description=description,
            is_private=is_private,
            created_by=principal,
        )
        self.db.add(ch)
        await self.db.flush()
        await self.db.refresh(ch)
        if is_private:
            self.db.add(
                TeamMember(
                    org_id=self.team_org, channel_id=ch.id, principal=principal, role="member"
                )
            )
            await self.db.flush()
        return serialize_channel(ch, unread=0)

    async def update_channel(
        self,
        channel_id: uuid.UUID,
        *,
        display_name: str | None,
        description: str | None,
        is_archived: bool | None,
        principal: str,
        user_id: uuid.UUID,
        category: str | None = None,
        sort_order: int | None = None,
    ) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        gated = bool(ch.is_private) or ch.kind == "dm"
        if gated:
            member_row = (
                await self.db.execute(
                    select(TeamMember.id).where(
                        TeamMember.channel_id == ch.id,
                        TeamMember.principal == principal,
                        TeamMember.org_id == self.team_org,
                    )
                )
            ).scalar_one_or_none()
            owner_row = (
                await self.db.execute(
                    select(OrgMember.role).where(
                        OrgMember.org_id == self.team_org, OrgMember.user_id == user_id
                    )
                )
            ).scalar_one_or_none()
            allowed = member_row is not None or owner_row == "owner"
            if not allowed:
                raise NotFound("channel not found")
        if display_name is not None:
            ch.display_name = display_name
        if description is not None:
            ch.description = description
        if is_archived is not None:
            ch.is_archived = is_archived
        if category is not None:
            if category not in ("channels", "notifications"):
                raise InvalidInput("category must be channels or notifications")
            ch.category = category
        if sort_order is not None:
            if isinstance(sort_order, bool) or not isinstance(sort_order, int) or sort_order < 0:
                raise InvalidInput("sort_order must be a nonnegative integer")
            ch.sort_order = sort_order
        await self.db.flush()
        await self.db.refresh(ch)
        return serialize_channel(ch)

    async def delete_channel(self, channel_id: uuid.UUID, *, user_id: uuid.UUID) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        if ch.kind == "dm":
            raise BadRequest("direct messages cannot be deleted (mute or archive instead)")
        member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == self.team_org, OrgMember.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if member is None or member.role != "owner":
            raise Forbidden("only an owner can delete a channel")
        actor_was_member = (
            await self.db.execute(
                select(TeamMember.id).where(
                    TeamMember.channel_id == ch.id,
                    TeamMember.principal == f"user:{user_id}",
                    TeamMember.org_id == self.team_org,
                )
            )
        ).scalar_one_or_none() is not None
        await self.db.delete(ch)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.team_org,
            actor_user_id=user_id,
            action="team_channel_deleted",
            target_type="team_channel",
            target_id=str(channel_id),
            meta={"name": ch.name, "actor_was_member": actor_was_member},
        )
        return {"deleted": True, "id": str(channel_id)}

    async def list_messages(
        self,
        channel_id: uuid.UUID,
        *,
        after_seq: int | None,
        before_seq: int | None,
        thread_root_id: uuid.UUID | None,
        include_replies: bool,
        limit: int,
        principal: str,
    ) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        await self._require_channel_access(ch, principal)
        stmt = select(TeamMessage).where(
            TeamMessage.org_id == self.team_org, TeamMessage.channel_id == channel_id
        )
        if thread_root_id is not None:
            stmt = stmt.where(TeamMessage.thread_root_id == thread_root_id)
        elif not include_replies:
            stmt = stmt.where(TeamMessage.thread_root_id.is_(None))
        if after_seq is not None:
            stmt = stmt.where(TeamMessage.seq > after_seq).order_by(TeamMessage.seq.asc())
        elif before_seq is not None:
            stmt = stmt.where(TeamMessage.seq < before_seq).order_by(TeamMessage.seq.desc())
        else:
            stmt = stmt.order_by(TeamMessage.seq.desc())
        rows = (await self.db.execute(stmt.limit(limit))).scalars().all()
        rows = sorted(rows, key=lambda msg: msg.seq)
        return {"messages": [serialize_message(msg) for msg in rows]}

    async def set_read(
        self, channel_id: uuid.UUID, principal: str, seq: int, channel: TeamChannel | None = None
    ) -> None:
        ch = channel or await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        member = (
            await self.db.execute(
                select(TeamMember).where(
                    TeamMember.channel_id == channel_id, TeamMember.principal == principal
                )
            )
        ).scalar_one_or_none()
        if member is None:
            gated = bool(ch.is_private) or ch.kind == "dm"
            if gated:
                raise NotFound("channel not found")
            self.db.add(
                TeamMember(
                    org_id=self.team_org,
                    channel_id=channel_id,
                    principal=principal,
                    last_read_seq=seq,
                )
            )
        elif seq > member.last_read_seq:
            member.last_read_seq = seq
        await self.db.flush()

    async def create_message(
        self,
        channel_id: uuid.UUID,
        *,
        body: str | None,
        attachments: list[dict] | None,
        thread_root_id: uuid.UUID | None,
        principal: str,
        display_name: str,
        user_id: uuid.UUID,
    ) -> dict[str, Any]:
        if not (body and body.strip()) and (not attachments):
            raise InvalidInput("message body or attachments required")
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        await self._require_channel_access(ch, principal)
        thread_root_id = await self._resolve_thread_root(channel_id, thread_root_id)
        mentions = await resolve_mentions(self.db, self.team_org, parse_mentions(body))
        attachments = await self._validate_attachments(attachments, channel_id=channel_id)
        msg = await post_message(
            self.db,
            org_id=self.team_org,
            channel=ch,
            author=principal,
            author_name=display_name,
            body=body,
            attachments=attachments,
            mentions=mentions,
            thread_root_id=thread_root_id,
        )
        await self._link_attachments(attachments, msg)
        await self.set_read(channel_id, principal, msg.seq, channel=ch)
        await fanout_message(self.db, org_id=self.team_org, channel=ch, msg=msg)
        for mention in mentions:
            target_id = principal_user_id(mention)
            if target_id is None or target_id == user_id:
                continue
            await record_activity(
                self.db,
                org_id=self.team_org,
                contact_id=None,
                kind="team_mention",
                body=(body or "")[:280],
                actor=principal,
                meta={
                    "target_user_id": str(target_id),
                    "channel_id": str(ch.id),
                    "channel_name": ch.name,
                },
            )
        return serialize_message(msg)

    async def _require_own_message(self, message_id: uuid.UUID, principal: str) -> TeamMessage:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        if msg.author != principal:
            raise Forbidden("can only edit your own messages")
        return msg

    async def edit_message(
        self, message_id: uuid.UUID, *, body: str, principal: str
    ) -> dict[str, Any]:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        ch = await get_channel_by_id(self.db, self.team_org, msg.channel_id)
        if ch is None:
            raise NotFound("message not found")
        await self._require_channel_access(ch, principal, missing="message not found")
        if msg.author != principal:
            raise Forbidden("can only edit your own messages")
        msg.body = body
        msg.mentions = parse_mentions(body)
        msg.edited_at = func.now()
        await self.db.flush()
        await self.db.refresh(msg)
        return serialize_message(msg)

    async def delete_message(self, message_id: uuid.UUID, *, principal: str) -> None:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        ch = await get_channel_by_id(self.db, self.team_org, msg.channel_id)
        if ch is None:
            raise NotFound("message not found")
        await self._require_channel_access(ch, principal, missing="message not found")
        if msg.author != principal:
            raise Forbidden("can only delete your own messages")
        msg.deleted_at = func.now()
        await self.db.flush()

    async def add_reaction(
        self, message_id: uuid.UUID, *, emoji: str, principal: str
    ) -> dict[str, Any]:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        ch = await get_channel_by_id(self.db, self.team_org, msg.channel_id)
        if ch is None:
            raise NotFound("message not found")
        await self._require_channel_access(ch, principal, missing="message not found")
        existing = (
            await self.db.execute(
                select(TeamReaction).where(
                    TeamReaction.message_id == message_id,
                    TeamReaction.principal == principal,
                    TeamReaction.emoji == emoji,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.db.add(
                TeamReaction(
                    org_id=self.team_org, message_id=message_id, principal=principal, emoji=emoji
                )
            )
            await self.db.flush()
        return {"ok": True}

    async def remove_reaction(self, message_id: uuid.UUID, *, emoji: str, principal: str) -> None:
        msg = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == message_id, TeamMessage.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if msg is None:
            raise NotFound("message not found")
        ch = await get_channel_by_id(self.db, self.team_org, msg.channel_id)
        if ch is None:
            raise NotFound("message not found")
        await self._require_channel_access(ch, principal, missing="message not found")
        existing = (
            await self.db.execute(
                select(TeamReaction).where(
                    TeamReaction.message_id == message_id,
                    TeamReaction.principal == principal,
                    TeamReaction.emoji == emoji,
                    TeamReaction.org_id == self.team_org,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            await self.db.delete(existing)
            await self.db.flush()

    async def mark_read(self, channel_id: uuid.UUID, *, seq: int, principal: str) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        await self._require_channel_access(ch, principal)
        await self.set_read(channel_id, principal, seq, channel=ch)
        return {"ok": True}

    async def search(self, q: str, *, limit: int, principal: str) -> dict[str, Any]:
        rows = (
            (
                await self.db.execute(
                    text(
                        "\n                    SELECT m.* FROM crm.team_messages m\n                    JOIN crm.team_channels c ON c.id = m.channel_id AND c.org_id = m.org_id\n                    WHERE m.org_id = :org\n                      AND m.deleted_at IS NULL\n                      AND m.search_vector @@ websearch_to_tsquery('english', :q)\n                      AND (\n                        (c.is_private IS FALSE AND c.kind <> 'dm')\n                        OR EXISTS (SELECT 1 FROM crm.team_members tm\n                          WHERE tm.channel_id = c.id\n                            AND tm.principal = :me\n                            AND tm.org_id = :org)\n                      )\n                    ORDER BY m.seq DESC\n                    LIMIT :lim\n                    "
                    ),
                    {"org": str(self.team_org), "q": q, "lim": limit, "me": principal},
                )
            )
            .mappings()
            .all()
        )
        return {
            "results": [
                {
                    "id": str(row["id"]),
                    "seq": row["seq"],
                    "channel_id": str(row["channel_id"]),
                    "thread_root_id": str(row["thread_root_id"]) if row["thread_root_id"] else None,
                    "author": row["author"],
                    "author_name": row["author_name"],
                    "body": row["body"],
                    "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                }
                for row in rows
            ]
        }

    async def directory(self, *, principal: str) -> dict[str, Any]:
        members = (
            (
                await self.db.execute(
                    select(OrgMember.user_id).where(OrgMember.org_id == self.team_org)
                )
            )
            .scalars()
            .all()
        )
        idents = await resolve_user_identities(self.db, list(members))
        people: list[dict] = []
        for uid in members:
            ident = idents.get(uid) or {}
            person = f"user:{uid}"
            people.append(
                {
                    "principal": person,
                    "name": ident.get("name") or str(uid)[:8],
                    "email": ident.get("email"),
                    "is_self": person == principal,
                }
            )
        people.append({"principal": BOT_PRINCIPAL, "name": BOT_NAME, "is_bot": True})
        return {"members": people}

    def _dm_peer_principal(self, channel: TeamChannel, me: str) -> str | None:
        parts = (channel.meta or {}).get("participants") or []
        for part in parts:
            if part != me:
                return part
        return None

    async def _serialize_dm(
        self, channel: TeamChannel, me: str, *, unread: int = 0, idents: dict | None = None
    ) -> dict[str, Any]:
        out = serialize_channel(channel, unread=unread)
        peer = self._dm_peer_principal(channel, me)
        peer_uid = principal_user_id(peer) if peer else None
        if idents is None and peer_uid is not None:
            idents = await resolve_user_identities(self.db, [peer_uid])
        ident = (idents or {}).get(peer_uid) if peer_uid else None
        out["peer_principal"] = peer
        out["display_name"] = (ident or {}).get("name") or (
            str(peer_uid)[:8] if peer_uid else "Direct message"
        )
        out["peer_email"] = (ident or {}).get("email")
        return out

    async def create_dm(self, *, user_id: uuid.UUID, principal: str) -> dict[str, Any]:
        other = f"user:{user_id}"
        if other == principal:
            raise InvalidInput("cannot DM yourself")
        is_member = (
            await self.db.execute(
                select(OrgMember.user_id).where(
                    OrgMember.org_id == self.team_org, OrgMember.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if is_member is None:
            raise NotFound("user is not a member of this team")
        ch = await ensure_dm_channel(self.db, self.team_org, principal, other)
        return await self._serialize_dm(ch, principal)

    async def list_dms(self, *, principal: str) -> dict[str, Any]:
        chans = (
            (
                await self.db.execute(
                    select(TeamChannel)
                    .join(TeamMember, TeamMember.channel_id == TeamChannel.id)
                    .where(
                        TeamChannel.org_id == self.team_org,
                        TeamChannel.kind == "dm",
                        TeamMember.principal == principal,
                    )
                )
            )
            .scalars()
            .all()
        )
        if not chans:
            return {"dms": []}
        unread_rows = (
            await self.db.execute(
                text(
                    "\n                    SELECT m.channel_id, count(*) AS n\n                    FROM crm.team_messages m\n                    LEFT JOIN crm.team_members tm\n                      ON tm.channel_id = m.channel_id AND tm.principal = :me\n                    WHERE m.org_id = :org AND m.deleted_at IS NULL\n                      AND m.author <> :me\n                      AND m.seq > COALESCE(tm.last_read_seq, 0)\n                      AND m.channel_id = ANY(:ids)\n                    GROUP BY m.channel_id\n                    "
                ),
                {"me": principal, "org": str(self.team_org), "ids": [ch.id for ch in chans]},
            )
        ).all()
        unread = {str(cid): int(n) for cid, n in unread_rows}
        peer_uids = []
        for ch in chans:
            peer = self._dm_peer_principal(ch, principal)
            uid = principal_user_id(peer) if peer else None
            if uid is not None:
                peer_uids.append(uid)
        idents = await resolve_user_identities(self.db, peer_uids)
        return {
            "dms": [
                await self._serialize_dm(
                    ch, principal, unread=unread.get(str(ch.id), 0), idents=idents
                )
                for ch in chans
            ]
        }

    async def upload_attachment(
        self, channel_id: uuid.UUID, *, data: bytes, filename: str | None, principal: str
    ) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        await self._require_channel_access(ch, principal)
        sniffed = content_sniff.sniff_chat_content(data)
        if sniffed is None:
            allowed = ", ".join(sorted(content_sniff.ALLOWED_CHAT_MIME))
            raise InvalidInput(
                f"unsupported or unrecognized file type ({len(data)} bytes); allowed: {allowed}; SVG/HTML/executables are never accepted"
            )
        res = await storage.upload_chat_file(
            org_id=str(self.team_org), data=data, content_type=sniffed[0], filename=filename
        )
        if not res.get("ok"):
            raise BadRequest(res.get("error") or "upload failed")
        row = TeamAttachment(
            org_id=self.team_org,
            channel_id=ch.id,
            message_id=None,
            bucket=res["bucket"],
            object_path=res["path"],
            filename=res.get("filename"),
            size=res.get("size") or 0,
            content_type=res["content_type"],
        )
        self.db.add(row)
        await self.db.flush()
        is_image = (res["content_type"] or "").startswith("image/")
        return {
            "attachment": {
                "id": str(row.id),
                "type": "image" if is_image else "file",
                "url": f"/api/v1/team/attachments/{row.id}",
                "filename": res.get("filename"),
                "size": res.get("size"),
                "content_type": res.get("content_type"),
            }
        }

    async def _resolve_thread_root(
        self, channel_id: uuid.UUID, thread_root_id: uuid.UUID | None
    ) -> uuid.UUID | None:
        """Resolve a human reply onto the actual same-channel root, or refuse."""
        if thread_root_id is None:
            return None
        row = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == thread_root_id,
                    TeamMessage.org_id == self.team_org,
                    TeamMessage.channel_id == channel_id,
                )
            )
        ).scalar_one_or_none()
        if row is None or row.deleted_at is not None:
            raise InvalidInput("thread root not found in this channel")
        if row.thread_root_id is None:
            return row.id
        root = (
            await self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == row.thread_root_id,
                    TeamMessage.org_id == self.team_org,
                    TeamMessage.channel_id == channel_id,
                )
            )
        ).scalar_one_or_none()
        if root is None or root.deleted_at is not None or root.thread_root_id is not None:
            raise InvalidInput("thread root not found in this channel")
        return root.id

    async def _validate_attachments(
        self, attachments: list[dict] | None, *, channel_id: uuid.UUID
    ) -> list[dict] | None:
        """Validate uploaded-file attachment dicts before persistence."""
        if not attachments:
            return attachments
        parsed: list[tuple[int, dict, uuid.UUID | None]] = []
        seen: set[uuid.UUID] = set()
        lock_ids: list[uuid.UUID] = []
        for i, att in enumerate(attachments):
            if not isinstance(att, dict):
                raise InvalidInput(f"attachment #{i + 1} must be an object")
            if not {"id", "type", "url"} & att.keys():
                parsed.append((i, att, None))
                continue
            raw_id = att.get("id")
            if not raw_id or not str(raw_id).strip():
                raise InvalidInput(
                    f"attachment #{i + 1} has no id (stale upload?); re-upload the file"
                )
            try:
                att_id = uuid.UUID(str(raw_id))
            except (TypeError, ValueError):
                raise InvalidInput(f"attachment #{i + 1} has a malformed id") from None
            if att_id in seen:
                raise InvalidInput(f"attachment #{i + 1} repeats an id already in this message")
            seen.add(att_id)
            lock_ids.append(att_id)
            parsed.append((i, att, att_id))
        locked: dict[uuid.UUID, TeamAttachment] = {}
        for att_id in sorted(lock_ids, key=lambda x: str(x)):
            row = (
                await self.db.execute(
                    select(TeamAttachment)
                    .where(TeamAttachment.id == att_id, TeamAttachment.org_id == self.team_org)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None:
                raise InvalidInput("attachment not found in this workspace")
            if row.purged_at is not None:
                raise InvalidInput("attachment is no longer available")
            if row.channel_id is None or row.channel_id != channel_id:
                raise InvalidInput("attachment does not belong to this channel")
            if row.message_id is not None:
                raise InvalidInput("attachment is already attached to a message")
            locked[att_id] = row
        canonical: list[dict] = []
        for i, att, att_id in parsed:
            if att_id is None:
                canonical.append(att)
                continue
            row = locked[att_id]
            is_image = (row.content_type or "").startswith("image/")
            canonical.append(
                {
                    "id": str(row.id),
                    "type": "image" if is_image else "file",
                    "url": f"/api/v1/team/attachments/{row.id}",
                    "filename": row.filename,
                    "size": int(row.size),
                    "content_type": row.content_type,
                }
            )
        return canonical

    async def _link_attachments(self, attachments: list[dict] | None, msg: TeamMessage) -> None:
        if not attachments:
            return
        for att in attachments:
            if not isinstance(att, dict) or not att.get("id"):
                continue
            try:
                att_id = uuid.UUID(str(att["id"]))
            except (TypeError, ValueError):
                continue
            row = (
                await self.db.execute(
                    select(TeamAttachment)
                    .where(TeamAttachment.id == att_id, TeamAttachment.org_id == self.team_org)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None or row.purged_at is not None or row.message_id is not None:
                raise InvalidInput("attachment is no longer available to link")
            if row.channel_id is not None and row.channel_id != msg.channel_id:
                raise InvalidInput("attachment does not belong to this channel")
            row.message_id = msg.id
            await self.db.flush()

    async def get_attachment(self, attachment_id: uuid.UUID, *, principal: str) -> dict[str, Any]:
        row = (
            await self.db.execute(
                select(TeamAttachment).where(
                    TeamAttachment.id == attachment_id, TeamAttachment.org_id == self.team_org
                )
            )
        ).scalar_one_or_none()
        if row is None or row.purged_at is not None:
            raise NotFound("attachment not found")
        if row.channel_id is not None:
            ch = await get_channel_by_id(self.db, self.team_org, row.channel_id)
            if ch is None:
                raise NotFound("attachment not found")
            await self._require_channel_access(ch, principal, missing="attachment not found")
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "channel_id": str(row.channel_id) if row.channel_id else None,
            "message_id": str(row.message_id) if row.message_id else None,
            "bucket": row.bucket,
            "object_path": row.object_path,
            "filename": row.filename,
            "size": int(row.size),
            "content_type": row.content_type,
            "purged_at": row.purged_at.isoformat() if row.purged_at else None,
        }

    async def set_mute(
        self, channel_id: uuid.UUID, *, muted: bool, principal: str
    ) -> dict[str, Any]:
        ch = await get_channel_by_id(self.db, self.team_org, channel_id)
        if ch is None:
            raise NotFound("channel not found")
        await self._require_channel_access(ch, principal)
        member = (
            await self.db.execute(
                select(TeamMember).where(
                    TeamMember.channel_id == channel_id, TeamMember.principal == principal
                )
            )
        ).scalar_one_or_none()
        if member is None:
            gated = bool(ch.is_private) or ch.kind == "dm"
            if gated:
                return {"ok": True, "muted": muted}
            self.db.add(
                TeamMember(
                    org_id=self.team_org, channel_id=channel_id, principal=principal, muted=muted
                )
            )
        else:
            member.muted = muted
        await self.db.flush()
        return {"ok": True, "muted": muted}
