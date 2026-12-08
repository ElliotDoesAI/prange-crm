from __future__ import annotations
from src.core.config import settings as product_settings
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.models.organization import Organization, OrgMember
from src.core.models.team import TeamChannel, TeamMember, TeamMessage
from src.services import push as push_svc
from src.services.email_accounts import canonical_org_account, fresh_access_token
from src.services.team_chat import principal_user_id, resolve_user_identities

try:
    from src.services.collaboration._team_access import channel_is_gated, channel_member_principals
except ImportError:

    def channel_is_gated(channel: Any) -> bool:
        return bool(getattr(channel, "is_private", False)) or getattr(channel, "kind", "") == "dm"

    async def channel_member_principals(
        db: AsyncSession, channel_id: uuid.UUID, org_id: uuid.UUID
    ) -> list[str]:
        rows = (
            (
                await db.execute(
                    select(TeamMember.principal).where(
                        TeamMember.channel_id == channel_id, TeamMember.org_id == org_id
                    )
                )
            )
            .scalars()
            .all()
        )
        return list(rows)


log = logging.getLogger(__name__)


def _mention_user_ids(mentions: list[str] | None) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    for m in mentions or []:
        uid = principal_user_id(m)
        if uid is not None and uid not in out:
            out.append(uid)
    return out


async def _muted_user_ids(db: AsyncSession, channel_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        (
            await db.execute(
                select(TeamMember.principal).where(
                    TeamMember.channel_id == channel_id, TeamMember.muted.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    out: set[uuid.UUID] = set()
    for p in rows:
        uid = principal_user_id(p)
        if uid is not None:
            out.add(uid)
    return out


async def _dm_peer_ids(
    db: AsyncSession, channel: TeamChannel, author_uid: uuid.UUID | None
) -> list[uuid.UUID]:
    rows = (
        (await db.execute(select(TeamMember.principal).where(TeamMember.channel_id == channel.id)))
        .scalars()
        .all()
    )
    out: list[uuid.UUID] = []
    for p in rows:
        uid = principal_user_id(p)
        if uid is not None and uid != author_uid and (uid not in out):
            out.append(uid)
    return out


async def fanout_message(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    channel: TeamChannel,
    msg: TeamMessage,
    push_transport: Any = None,
    email_sender: Any = None,
    web_push_transport: Any = None,
) -> dict[str, Any]:
    result = {
        "push_sent": 0,
        "mention_push_sent": 0,
        "web_push_sent": 0,
        "emails_sent": 0,
        "recipients": 0,
        "mentioned": 0,
        "dropped_mentions": 0,
    }
    try:
        author_uid = principal_user_id(msg.author)
        is_dm = channel.kind == "dm"
        mention_ids = _mention_user_ids(msg.mentions)
        mention_set = set(mention_ids)
        gated = channel_is_gated(channel)
        if is_dm:
            base_ids = await _dm_peer_ids(db, channel, author_uid)
            plain_ids = [uid for uid in base_ids if uid not in mention_set]
            notify_mention_ids = [uid for uid in mention_ids if uid in set(base_ids)]
        elif gated:
            principals = await channel_member_principals(db, channel.id, org_id)
            member_uids: list[uuid.UUID] = []
            seen: set[uuid.UUID] = set()
            for p in principals:
                uid = principal_user_id(p)
                if uid is not None and uid not in seen:
                    member_uids.append(uid)
                    seen.add(uid)
            member_set = set(member_uids)
            notify_mention_ids = [
                uid for uid in mention_ids if uid in member_set and uid != author_uid
            ]
            result["dropped_mentions"] = sum((1 for uid in mention_ids if uid not in member_set))
            muted = await _muted_user_ids(db, channel.id)
            mention_notify_set = set(notify_mention_ids)
            plain_ids = [
                uid
                for uid in member_uids
                if uid != author_uid and uid not in muted and (uid not in mention_notify_set)
            ]
            base_ids = [uid for uid in member_uids if uid != author_uid]
        else:
            member_ids = (
                (await db.execute(select(OrgMember.user_id).where(OrgMember.org_id == org_id)))
                .scalars()
                .all()
            )
            muted = await _muted_user_ids(db, channel.id)
            base_ids = [uid for uid in member_ids if uid != author_uid and uid not in muted]
            plain_ids = [uid for uid in base_ids if uid not in mention_set]
            notify_mention_ids = list(mention_set)
        result["recipients"] = len(set(plain_ids) | set(notify_mention_ids))
        result["mentioned"] = len(notify_mention_ids)
        data = {
            "author_name": msg.author_name or "Someone",
            "body": (msg.body or "")[:120],
            "channel_id": str(channel.id),
            "channel_name": channel.name,
            "channel_kind": channel.kind,
            "message_id": str(msg.id),
        }
        if plain_ids:
            result["push_sent"] = await push_svc.notify_org(
                db,
                org_id=org_id,
                event="team_dm" if is_dm else "team_message",
                data=data,
                user_ids=plain_ids,
                transport=push_transport,
            )
        if notify_mention_ids:
            result["mention_push_sent"] = await push_svc.notify_org(
                db,
                org_id=org_id,
                event="team_dm" if is_dm else "team_mention",
                data=data,
                user_ids=notify_mention_ids,
                transport=push_transport,
            )
        web_ids = list(base_ids) if is_dm else list(set(plain_ids) | set(notify_mention_ids))
        if web_ids:
            from src.services import web_push as web_push_svc

            author = msg.author_name or "Someone"
            if is_dm:
                wtitle = f"{author} (DM)"
            elif notify_mention_ids and (not plain_ids):
                wtitle = f"{author} mentioned you"
            else:
                wtitle = f"{author} in #{channel.name}"
            wp = await web_push_svc.send_web_push(
                db,
                user_ids=web_ids,
                title=wtitle,
                body=(msg.body or "")[:140] or "New message",
                data={
                    "url": f"/dashboard/team?channel={channel.id}",
                    "channel_id": str(channel.id),
                    "tag": f"team-{channel.id}",
                },
                transport=web_push_transport,
            )
            result["web_push_sent"] = wp.get("sent", 0)
        email_targets = set(notify_mention_ids)
        if is_dm:
            email_targets |= set(base_ids)
        if email_targets:
            result["emails_sent"] = await _email_targets(
                db,
                org_id=org_id,
                channel=channel,
                msg=msg,
                user_ids=list(email_targets),
                sender=email_sender,
            )
    except Exception as exc:
        log.warning("team_notify.fanout_failed channel=%s %s", channel.name, str(exc)[:200])
    return result


async def _email_targets(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    channel: TeamChannel,
    msg: TeamMessage,
    user_ids: list[uuid.UUID],
    sender: Any = None,
) -> int:
    idents = await resolve_user_identities(db, user_ids)
    recipients: list[str] = []
    for uid in user_ids:
        ident = idents.get(uid)
        email = ident.get("email") if ident else None
        if email:
            recipients.append(str(email))
    if not recipients:
        return 0
    org = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    if org is None:
        return 0
    is_dm = channel.kind == "dm"
    label = "messaged you directly" if is_dm else f"mentioned you in #{channel.name}"
    author = msg.author_name or "A teammate"
    preview = (msg.body or "").strip()[:600]
    link = f"{app_settings.app_base_url.rstrip('/')}/dashboard/team?channel={channel.id}"
    subject = f"{author} {label}"
    body = f"{author} {label} on team chat.\n\n{preview}\n\nOpen the conversation:\n{link}"
    if sender is not None:
        try:
            return int(await sender(recipients, subject, body))
        except Exception as exc:
            log.warning("team_notify.email_inject_failed %s", type(exc).__name__)
            return 0
    try:
        from src.integrations import google_mail

        acct = await canonical_org_account(db, org_id, require_scope="gmail.send")
        if acct is None and org.parent_org_id:
            acct = await canonical_org_account(db, org.parent_org_id, require_scope="gmail.send")
        if acct is None:
            log.warning("team_notify.no_sender org=%s", org_id)
            return 0
        access_token = await fresh_access_token(db, acct)
        sent = 0
        for to in recipients:
            res = await google_mail.send_email(
                from_email=acct.email,
                access_token=access_token,
                to=to,
                subject=subject,
                body_text=body,
                from_name=f"{product_settings.app_name}",
            )
            if res.get("status") == "sent":
                sent += 1
        return sent
    except Exception as exc:
        log.warning("team_notify.email_failed org=%s %s", org_id, type(exc).__name__)
        return 0
