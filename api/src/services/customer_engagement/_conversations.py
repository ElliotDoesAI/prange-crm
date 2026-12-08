from __future__ import annotations
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from sqlalchemy import Select, Text, and_, cast, exists, or_, select, text, tuple_, update
from sqlalchemy import func as sa_func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity
from src.core.models.crm import Contact, Conversation, Tenant
from src.core.models.organization import OrgMember
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.permissions import audit
from src.core.scope import Scope
from src.integrations.telephony import send_sms
from src.services import conversation_sla as sla_svc
from src.services import feature_flags as ff
from src.services import inbox_views as views_svc
from src.services import snippets as snippets_svc
from src.services._errors import BadGateway, BadRequest, Conflict, Forbidden, InvalidInput, NotFound
from src.services.activity_identity import ActivityIdentityCollision, find_scoped_provider_activity
from src.services.custom_values import apply_custom_values, resolve_custom_values
from src.services.customer_engagement._email import (
    render_contact_tokens,
    send_email_in_conversation,
)
from src.services.email_accounts import org_email_from_name
from src.services.team_chat import resolve_user_identities
from src.services.timeline import actor_for_user

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ConversationPage:
    conversations: list[Conversation]
    total: int
    unread_by_contact: dict[uuid.UUID, int]
    sla_states: dict[uuid.UUID, str]


@dataclass(frozen=True, slots=True)
class ThreadBundle:
    conversation: Conversation
    activities: list[Activity]
    user_names: dict[str, str]
    contact_name: str | None
    has_more: bool = False
    next_before: str | None = None


def _history_cursor(act: Activity) -> str:
    stamp = act.created_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return f"v1:{stamp}:{act.id}"


def _parse_history_cursor(value: str) -> tuple[datetime, uuid.UUID]:
    if not isinstance(value, str) or not re.fullmatch(
        "v1:\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d{6}Z:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",
        value,
    ):
        raise InvalidInput("Invalid history cursor")
    try:
        return (
            datetime.strptime(value[3:30], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc),
            uuid.UUID(value[31:]),
        )
    except ValueError as exc:
        raise InvalidInput("Invalid history cursor") from exc


def _require_sms_accepted(result: object, *, org_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    status = result.get("status") if isinstance(result, dict) else None
    if status != "sent":
        outcome = status if status in ("failed", "queued", "refused") else "unknown"
        logger.warning(
            "conversations.sms_not_accepted org=%s conv=%s outcome=%s retry=false",
            org_id,
            conversation_id,
            outcome,
        )
        raise BadGateway(
            "SMS acceptance was not confirmed. Draft kept. Check message history before retrying."
        )


def _last_direction_clause(direction: str):
    a1 = Activity.__table__.alias("a1")
    a2 = Activity.__table__.alias("a2")
    newer = exists().where(
        and_(
            a2.c.conversation_id == a1.c.conversation_id,
            a2.c.org_id == a1.c.org_id,
            a2.c.kind.in_(("sms", "email")),
            tuple_(a2.c.created_at, a2.c.id) > tuple_(a1.c.created_at, a1.c.id),
        )
    )
    return exists().where(
        and_(
            a1.c.conversation_id == Conversation.id,
            a1.c.org_id == Conversation.org_id,
            a1.c.kind.in_(("sms", "email")),
            a1.c.direction == direction,
            ~newer,
        )
    )


def apply_inbox_filters(stmt: Select, filters: dict) -> Select:
    mode = filters.get("view", "all")
    if mode == "unread":
        stmt = stmt.where(Conversation.unread_count > 0)
    elif mode == "read":
        stmt = stmt.where(Conversation.unread_count == 0)
    elif mode == "starred":
        stmt = stmt.where(Conversation.starred.is_(True))
    assigned_to = filters.get("assigned_to")
    if assigned_to:
        stmt = stmt.where(Conversation.assigned_to == uuid.UUID(str(assigned_to)))
    channel = filters.get("channel")
    if channel:
        stmt = stmt.where(Conversation.channel == channel)
    tags = filters.get("tags")
    if tags:
        stmt = stmt.where(
            Conversation.contact.has(Contact.tags.op("?|")(cast(list(tags), ARRAY(Text))))
        )
    direction = filters.get("direction")
    if direction:
        stmt = stmt.where(_last_direction_clause(direction))
    return stmt


def _apply_overdue_filter(stmt: Select, now: datetime, response_minutes: int) -> Select:
    cutoff = sla_svc.overdue_cutoff(now=now, response_minutes=response_minutes)
    return stmt.where(
        _last_direction_clause("inbound"),
        Conversation.last_message_at.isnot(None),
        Conversation.last_message_at < cutoff,
    )


def _is_pure_mode(filters: dict, mode) -> bool:
    if any((filters.get(k) for k in ("assigned_to", "tags", "channel", "direction"))):
        return False
    modes = (mode,) if isinstance(mode, str) else mode
    return filters.get("view", "all") in modes


def _stored_views(org) -> list:
    raw = (org.settings or {}).get("inbox_views")
    return raw if isinstance(raw, list) else []


def _thread_kinds():
    return or_(
        Activity.kind.in_(("sms", "email", "call", "webchat")),
        and_(
            Activity.kind == "note",
            Activity.actor == "system:draft",
            Activity.meta["suggestion"].astext == "true",
            Activity.meta["sent"].astext.is_(None),
            Activity.meta["dismissed"].astext.is_(None),
        ),
    )


class ConversationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _scoped_conversations(self) -> Select:
        return self.scope.select(Conversation)

    def _require_admin(self, detail: str) -> None:
        if self.scope.viewer.role not in ADMIN_MEMBER_ROLES:
            raise Forbidden(detail)

    async def _persist_settings(self, key: str, value: list[dict]) -> None:
        blob = dict(self.scope.organization.settings or {})
        blob[key] = value
        self.scope.organization.settings = blob
        await self.db.flush()

    async def _load_conv(self, conversation_id: uuid.UUID) -> Conversation:
        conv = (
            await self.db.execute(
                self._scoped_conversations().where(Conversation.id == conversation_id)
            )
        ).scalar_one_or_none()
        if not conv:
            raise NotFound("Conversation not found")
        return conv

    async def _user_name_map(self, acts: list[Activity]) -> dict[str, str]:
        ids: list[uuid.UUID] = []
        seen: set[str] = set()
        for act in acts:
            if act.actor and act.actor.startswith("user:"):
                raw = act.actor.split(":", 1)[1]
                if raw in seen:
                    continue
                seen.add(raw)
                try:
                    ids.append(uuid.UUID(raw))
                except ValueError:
                    continue
        idents = await resolve_user_identities(self.db, ids)
        return {str(uid): v.get("name") or "" for uid, v in idents.items() if v.get("name")}

    async def _sla_state_map(
        self, conv_ids: list[uuid.UUID], now: datetime, cfg: dict
    ) -> dict[uuid.UUID, str]:
        if not conv_ids:
            return {}
        table = Activity.__table__
        last_rows = (
            await self.db.execute(
                select(table.c.conversation_id, table.c.created_at, table.c.direction)
                .where(
                    table.c.conversation_id.in_(conv_ids),
                    table.c.org_id == self.scope.organization_id,
                    table.c.kind.in_(("sms", "email")),
                )
                .distinct(table.c.conversation_id)
                .order_by(table.c.conversation_id, table.c.created_at.desc(), table.c.id.desc())
            )
        ).all()
        last_by_conv = {row.conversation_id: (row.created_at, row.direction) for row in last_rows}
        out: dict[uuid.UUID, str] = {}
        for cid in conv_ids:
            last_at, last_dir = last_by_conv.get(cid, (None, None))
            out[cid] = sla_svc.sla_state(
                last_message_at=last_at,
                last_direction=last_dir,
                now=now,
                response_minutes=cfg["response_minutes"],
                warning_ratio=cfg["warning_ratio"],
            )
        return out

    def _visible_siblings(self, conv: Conversation) -> Select:
        return self._scoped_conversations().where(
            Conversation.contact_id == conv.contact_id,
            or_(Conversation.status.is_distinct_from("archived"), Conversation.id == conv.id),
        )

    def _visible_activities(self, conv: Conversation) -> Select:
        return select(Activity).where(
            Activity.org_id == self.scope.organization_id,
            Activity.contact_id == conv.contact_id,
            or_(
                Activity.conversation_id.is_(None),
                Activity.conversation_id.in_(
                    self._visible_siblings(conv).with_only_columns(Conversation.id)
                ),
            ),
        )

    async def _thread_activities(
        self, conv: Conversation, *, limit: int, before: str | None = None
    ) -> tuple[list[Activity], bool, str | None]:
        if not 1 <= limit <= 500:
            raise InvalidInput("History limit must be between 1 and 500")
        stmt = self._visible_activities(conv).where(_thread_kinds())
        if before is not None:
            stamp, aid = _parse_history_cursor(before)
            anchor = (
                await self.db.execute(
                    self._visible_activities(conv)
                    .where(Activity.id == aid, Activity.created_at == stamp)
                    .limit(1)
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise InvalidInput("Invalid history cursor")
            stmt = stmt.where(tuple_(Activity.created_at, Activity.id) < tuple_(stamp, aid))
        rows = list(
            (
                await self.db.execute(
                    stmt.order_by(Activity.created_at.desc(), Activity.id.desc()).limit(limit + 1)
                )
            )
            .scalars()
            .all()
        )
        has_more = len(rows) > limit
        acts = list(reversed(rows[:limit]))
        return (acts, has_more, _history_cursor(acts[0]) if has_more else None)

    async def _lock_visible_siblings(self, conv: Conversation) -> list[uuid.UUID]:
        return list(
            (
                await self.db.execute(
                    self._visible_siblings(conv)
                    .with_only_columns(Conversation.id)
                    .order_by(Conversation.id)
                    .with_for_update(of=Conversation)
                )
            )
            .scalars()
            .all()
        )

    async def _clear_visible_unread(
        self, conv: Conversation, *, sibling_ids: list[uuid.UUID] | None = None
    ) -> None:
        if sibling_ids is None:
            sibling_ids = await self._lock_visible_siblings(conv)
        await self.db.execute(
            update(Conversation)
            .where(
                Conversation.org_id == self.scope.organization_id,
                Conversation.id.in_(sibling_ids),
                Conversation.unread_count > 0,
            )
            .values(unread_count=0)
            .execution_options(synchronize_session="fetch")
        )
        await self.db.flush()

    async def list(
        self,
        *,
        limit: int,
        offset: int,
        view: str | None,
        view_id: str | None,
        assigned_to: uuid.UUID | None,
        tag: str | None,
        channel: str | None,
        direction: str | None,
        search: str | None,
        overdue: bool | None,
        scope: str | None,
        archived: bool,
        sort: str,
        unread_only: bool = False,
    ) -> ConversationPage:
        base_filters: dict = {}
        if view_id:
            stored, _changed = views_svc.seed_system_views(_stored_views(self.scope.organization))
            match = next((item for item in stored if item.get("id") == view_id), None)
            if match is None:
                raise NotFound(f"view not found: {view_id}")
            base_filters = match.get("filters") or {}
        try:
            filters = views_svc.merge_params_into_filters(
                base_filters,
                view=view,
                assigned_to=str(assigned_to) if assigned_to else None,
                tag=tag,
                channel=channel,
                direction=direction,
            )
        except views_svc.InboxViewError as exc:
            raise InvalidInput(str(exc)) from exc
        base = self._scoped_conversations()
        if archived:
            base = base.where(Conversation.status == "archived")
        else:
            base = base.where(Conversation.status.is_distinct_from("archived"))
        search_q = (search or "").strip()
        if search_q:
            like = f"%{search_q.lower()}%"
            digits = re.sub("\\D", "", search_q)
            conds = [
                sa_func.lower(sa_func.coalesce(Contact.first_name, "")).like(like),
                sa_func.lower(sa_func.coalesce(Contact.last_name, "")).like(like),
                sa_func.lower(sa_func.coalesce(Contact.email, "")).like(like),
                sa_func.lower(sa_func.coalesce(Contact.company, "")).like(like),
                sa_func.lower(sa_func.coalesce(Conversation.last_message_preview, "")).like(like),
            ]
            if digits:
                conds.append(
                    sa_func.regexp_replace(
                        sa_func.coalesce(Contact.phone, ""), "[^0-9]", "", "g"
                    ).like(f"%{digits}%")
                )
            base = base.join(Contact, Contact.id == Conversation.contact_id).where(or_(*conds))
        else:
            base = apply_inbox_filters(base, filters)
        if unread_only:
            base = base.where(Conversation.unread_count > 0)
        org_settings = self.scope.organization.settings or {}
        sla_cfg = sla_svc.parse_sla_config(org_settings)
        sla_on = ff.flag_enabled(org_settings, "conversations.sla") and sla_cfg["enabled"]
        now = datetime.now(timezone.utc)
        if sla_on and overdue:
            base = _apply_overdue_filter(base, now, sla_cfg["response_minutes"])
        team_inbox_on = ff.flag_enabled(org_settings, "conversations.team_inbox")
        if team_inbox_on and scope == "mine":
            base = base.where(Conversation.assigned_to == self.scope.viewer.assignment_user_id)
        elif team_inbox_on and scope == "unassigned":
            base = base.where(Conversation.assigned_to.is_(None))
        filtered = base.subquery()
        sort_mode = (sort or "newest").strip().lower()
        name_expr = sa_func.lower(
            sa_func.coalesce(
                sa_func.nullif(
                    sa_func.trim(
                        sa_func.concat_ws(
                            " ",
                            sa_func.coalesce(Contact.company, ""),
                            sa_func.coalesce(Contact.first_name, ""),
                            sa_func.coalesce(Contact.last_name, ""),
                        )
                    ),
                    "",
                ),
                sa_func.coalesce(Contact.phone, ""),
            )
        )
        canonical = (
            select(
                filtered.c.id,
                filtered.c.contact_id,
                filtered.c.last_message_at,
                filtered.c.unread_count.label("unread_count"),
                name_expr.label("sort_name"),
            )
            .join(Contact, Contact.id == filtered.c.contact_id)
            .distinct(filtered.c.contact_id)
            .order_by(
                filtered.c.contact_id,
                filtered.c.last_message_at.desc().nullslast(),
                filtered.c.id.desc(),
            )
            .subquery()
        )
        if sort_mode == "oldest":
            page_order = [canonical.c.last_message_at.asc().nullsfirst()]
        elif sort_mode == "name":
            page_order = [
                canonical.c.sort_name.asc(),
                canonical.c.last_message_at.desc().nullslast(),
            ]
        elif sort_mode == "unread":
            page_order = [
                (canonical.c.unread_count > 0).desc(),
                canonical.c.last_message_at.desc().nullslast(),
            ]
        else:
            page_order = [canonical.c.last_message_at.desc().nullslast()]
        page_rows = (
            await self.db.execute(
                select(canonical.c.id, sa_func.count().over().label("total_count"))
                .order_by(*page_order, canonical.c.id)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        page_ids = [row.id for row in page_rows]
        if page_rows:
            total = int(page_rows[0].total_count)
        elif offset > 0:
            total = (
                await self.db.execute(select(sa_func.count()).select_from(canonical))
            ).scalar() or 0
        else:
            total = 0
        rows: list[Conversation] = []
        unread_by_contact: dict[uuid.UUID, int] = {}
        if page_ids:
            by_id = {
                conv.id: conv
                for conv in (
                    await self.db.execute(
                        self._scoped_conversations().where(Conversation.id.in_(page_ids))
                    )
                )
                .scalars()
                .all()
            }
            rows = [by_id[item] for item in page_ids if item in by_id]
            contact_ids = [conv.contact_id for conv in rows]
            for cid, tot in (
                await self.db.execute(
                    self._scoped_conversations()
                    .with_only_columns(
                        Conversation.contact_id, sa_func.sum(Conversation.unread_count)
                    )
                    .where(
                        Conversation.contact_id.in_(contact_ids),
                        Conversation.status == "archived"
                        if archived
                        else Conversation.status.is_distinct_from("archived"),
                    )
                    .group_by(Conversation.contact_id)
                )
            ).all():
                unread_by_contact[cid] = int(tot or 0)
        states: dict[uuid.UUID, str] = {}
        if sla_on and rows:
            states = await self._sla_state_map([conv.id for conv in rows], now, sla_cfg)
        return ConversationPage(
            conversations=rows, total=total, unread_by_contact=unread_by_contact, sla_states=states
        )

    async def list_views(self) -> list[dict]:
        views, changed = views_svc.seed_system_views(_stored_views(self.scope.organization))
        if changed:
            await self._persist_settings("inbox_views", views)
        return views

    async def replace_views(self, payload: list[dict]) -> list[dict]:
        self._require_admin("only owners/admins can manage inbox views")
        try:
            views = views_svc.validate_views(payload)
        except views_svc.InboxViewError as exc:
            raise InvalidInput(str(exc)) from exc
        await self._persist_settings("inbox_views", views)
        return views

    async def replace_snippets(self, payload: list[dict]) -> list[dict]:
        self._require_admin("only owners/admins can manage snippets")
        try:
            snippets = snippets_svc.validate_snippets(payload)
        except snippets_svc.SnippetError as exc:
            raise InvalidInput(str(exc)) from exc
        await self._persist_settings("snippets", snippets)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="snippets_replaced",
            impersonated=self.scope.impersonating,
            target_type="organization",
            target_id=str(self.scope.organization_id),
            meta={"count": len(snippets)},
        )
        return snippets

    async def view_counts(self) -> dict[str, int]:
        views, changed = views_svc.seed_system_views(_stored_views(self.scope.organization))
        if changed:
            await self._persist_settings("inbox_views", views)
        scoped = self._scoped_conversations().where(
            Conversation.status.is_distinct_from("archived")
        )
        sub = scoped.subquery()
        agg = (
            await self.db.execute(
                select(
                    sa_func.count(sa_func.distinct(sub.c.contact_id)).label("total"),
                    sa_func.count(sa_func.distinct(sub.c.contact_id))
                    .filter(sub.c.unread_count > 0)
                    .label("unread"),
                    sa_func.count(sa_func.distinct(sub.c.contact_id))
                    .filter(sub.c.starred.is_(True))
                    .label("starred"),
                ).select_from(sub)
            )
        ).one()
        total, unread, starred = (int(agg.total or 0), int(agg.unread or 0), int(agg.starred or 0))
        counts: dict[str, int] = {}
        for view in views:
            vid = view.get("id")
            if not vid:
                continue
            filters = view.get("filters") or {}
            if vid == "sys_unread" or _is_pure_mode(filters, "unread"):
                counts[vid] = unread
            elif vid == "sys_starred" or _is_pure_mode(filters, "starred"):
                counts[vid] = starred
            elif vid in ("sys_all", "sys_recents") or _is_pure_mode(filters, ("all", "recents")):
                counts[vid] = total
            else:
                try:
                    norm = views_svc.normalize_filters(filters)
                except views_svc.InboxViewError:
                    counts[vid] = 0
                    continue
                stmt = apply_inbox_filters(scoped, norm)
                stmt_sub = stmt.subquery()
                counts[vid] = int(
                    (
                        await self.db.execute(
                            select(
                                sa_func.count(sa_func.distinct(stmt_sub.c.contact_id))
                            ).select_from(stmt_sub)
                        )
                    ).scalar()
                    or 0
                )
        return counts

    async def set_starred(self, conversation_id: uuid.UUID, value: bool) -> Conversation:
        conv = await self._load_conv(conversation_id)
        conv.starred = value
        await self.db.flush()
        return conv

    async def mark_read(self, conversation_id: uuid.UUID) -> Conversation:
        conv = await self._load_conv(conversation_id)
        await self._clear_visible_unread(conv)
        return conv

    async def mark_unread(self, conversation_id: uuid.UUID) -> Conversation:
        conv = await self._load_conv(conversation_id)
        if not conv.unread_count:
            conv.unread_count = 1
            await self.db.flush()
        return conv

    async def assign(
        self, conversation_id: uuid.UUID, assigned_to: uuid.UUID | None
    ) -> Conversation:
        conv = await self._load_conv(conversation_id)
        if assigned_to is not None:
            member = (
                await self.db.execute(
                    select(OrgMember).where(
                        OrgMember.org_id == self.scope.organization_id,
                        OrgMember.user_id == assigned_to,
                    )
                )
            ).scalar_one_or_none()
            if member is None:
                raise InvalidInput("assignee is not a member of this org")
        conv.assigned_to = assigned_to
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="conversation_assigned",
            impersonated=self.scope.impersonating,
            target_type="conversation",
            target_id=str(conv.id),
            meta={"assigned_to": str(assigned_to) if assigned_to else None},
        )
        if assigned_to is not None and assigned_to != self.scope.user_id:
            try:
                contact = (
                    await self.db.execute(
                        select(Contact).where(
                            Contact.id == conv.contact_id,
                            Contact.org_id == self.scope.organization_id,
                        )
                    )
                ).scalar_one_or_none()
                from src.services.push import notify_org

                await notify_org(
                    self.db,
                    org_id=self.scope.organization_id,
                    event="conversation_assigned",
                    data={
                        "conversation_id": str(conv.id),
                        "contact_id": str(conv.contact_id) if conv.contact_id else None,
                        "contact_name": (contact.full_name if contact else None) or "",
                    },
                    user_ids=[assigned_to],
                )
            except Exception as exc:
                logger.warning("push.assign_notify_failed conv=%s %s", conv.id, type(exc).__name__)
        return conv

    async def archive(self, conversation_id: uuid.UUID, archived: bool) -> Conversation:
        conv = await self._load_conv(conversation_id)
        conv.status = "archived" if archived else "open"
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="conversation_archived" if archived else "conversation_restored",
            impersonated=self.scope.impersonating,
            target_type="conversation",
            target_id=str(conv.id),
            meta={"archived": archived},
        )
        return conv

    async def list_messages(
        self, conversation_id: uuid.UUID, *, limit: int, before: str | None = None
    ) -> ThreadBundle:
        conv = await self._load_conv(conversation_id)
        acts, has_more, next_before = await self._thread_activities(
            conv, limit=limit, before=before
        )
        return ThreadBundle(
            conversation=conv,
            activities=acts,
            user_names=await self._user_name_map(acts),
            contact_name=conv.contact.full_name if conv.contact else None,
            has_more=has_more,
            next_before=next_before,
        )

    async def overdue_count(self) -> int:
        settings_blob = self.scope.organization.settings or {}
        if not ff.flag_enabled(settings_blob, "conversations.sla"):
            return 0
        cfg = sla_svc.parse_sla_config(settings_blob)
        if not cfg["enabled"]:
            return 0
        now = datetime.now(timezone.utc)
        stmt = _apply_overdue_filter(
            self._scoped_conversations().where(Conversation.status.is_distinct_from("archived")),
            now,
            cfg["response_minutes"],
        )
        sub = stmt.subquery()
        return int(
            (
                await self.db.execute(select(sa_func.count(sa_func.distinct(sub.c.contact_id))))
            ).scalar()
            or 0
        )

    async def get_thread(
        self, conversation_id: uuid.UUID, *, limit: int, before: str | None = None
    ) -> ThreadBundle:
        sibling_ids = None
        if before is None:
            conv = await self._load_conv(conversation_id)
            sibling_ids = await self._lock_visible_siblings(conv)
        bundle = await self.list_messages(conversation_id, limit=limit, before=before)
        if sibling_ids is not None:
            await self._clear_visible_unread(bundle.conversation, sibling_ids=sibling_ids)
        return bundle

    async def send_message(
        self,
        conversation_id: uuid.UUID,
        *,
        body: str,
        channel: str | None,
        subject: str | None,
        media_urls: list[str] | None,
        cc: list[str] | None,
        bcc: list[str] | None,
        from_account: str | None,
    ) -> Activity:
        body = (body or "").strip()
        media_urls = [url.strip() for url in media_urls or [] if url and url.strip()]
        if not body and (not media_urls):
            raise BadRequest("message body required")
        conv = await self._load_conv(conversation_id)
        contact = conv.contact
        if not contact:
            raise NotFound("Conversation has no contact")
        send_channel = (channel or conv.channel or "sms").strip().lower()
        if send_channel not in ("sms", "email"):
            raise BadRequest("Only SMS and email sending are supported")
        if send_channel == "email":
            return await self._send_email(
                conv, contact, body=body, subject=subject, cc=cc, bcc=bcc, from_account=from_account
            )
        return await self._send_sms(conv, contact, body=body, media_urls=media_urls)

    async def _send_email(
        self,
        conv: Conversation,
        contact: Contact,
        *,
        body: str,
        subject: str | None,
        cc: list[str] | None,
        bcc: list[str] | None,
        from_account: str | None,
    ) -> Activity:
        if not body:
            raise BadRequest("email body required")
        act = await send_email_in_conversation(
            self.db,
            org_id=self.scope.organization_id,
            conv=conv,
            contact=contact,
            body=body,
            actor=actor_for_user(self.scope.user_id),
            subject=subject,
            cc=cc,
            bcc=bcc,
            from_name=org_email_from_name(self.scope.organization),
            from_account=from_account,
        )
        await self.db.refresh(act)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="message_sent",
            impersonated=self.scope.impersonating,
            target_type="conversation",
            target_id=str(conv.id),
            meta={"channel": "email", "conversation_id": str(conv.id)},
        )
        return act

    async def _send_sms(
        self, conv: Conversation, contact: Contact, *, body: str, media_urls: list[str]
    ) -> Activity:
        if not contact.phone:
            raise BadRequest("contact has no phone number")
        if contact.dnc:
            raise Forbidden("contact is on the DNC list")
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == self.scope.organization_id))
        ).scalar_one_or_none()
        if not tenant:
            raise Conflict("org has no tenant - provision first")
        if body and "{{" in body:
            body = apply_custom_values(
                render_contact_tokens(body, contact),
                await resolve_custom_values(self.db, self.scope.organization_id),
            )
        sms_from = tenant.sms_number or tenant.primary_number
        try:
            result = await send_sms(
                db=self.db,
                location_id=tenant.location_id,
                to=contact.phone,
                body=body,
                from_number=sms_from,
                webchat_thread=conv.id if conv.channel == "webchat" else None,
                media_urls=media_urls or None,
            )
        except Exception:
            logger.warning(
                "conversations.send_sms_uncertain org=%s conv=%s retry=false",
                self.scope.organization_id,
                conv.id,
            )
            raise BadGateway(
                "SMS acceptance was not confirmed. Draft kept. Check message history before retrying."
            ) from None
        _require_sms_accepted(result, org_id=self.scope.organization_id, conversation_id=conv.id)
        logger.info('conversations.send_sms org=%s conv=%s contact=%s status=%s pmid=%s media=%s', self.scope.organization_id, conv.id, contact.id, result.get('status', 'queued'), result.get('provider_message_id'), len(media_urls))
        act_meta = {
            "status": result.get("status", "queued"),
            "from_number": sms_from,
            "to_number": contact.phone,
        }
        if media_urls:
            act_meta["media_urls"] = media_urls
        act = Activity(
            org_id=self.scope.organization_id,
            conversation_id=conv.id,
            contact_id=contact.id,
            kind="sms",
            direction="outbound",
            body=body,
            actor=actor_for_user(self.scope.user_id),
            provider_message_id=result.get("provider_message_id"),
            meta=act_meta,
        )
        self.db.add(act)
        conv.last_message_at = datetime.now(timezone.utc)
        conv.last_message_preview = (body or ("📎 Attachment" if media_urls else ""))[:280]
        await self.db.flush()
        await self.db.refresh(act)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="message_sent",
            impersonated=self.scope.impersonating,
            target_type="conversation",
            target_id=str(conv.id),
            meta={"channel": "sms", "conversation_id": str(conv.id), "media": len(media_urls)},
        )
        return act

    async def open(self, contact_id: uuid.UUID) -> Conversation:
        contact = (
            await self.db.execute(
                select(Contact).where(
                    Contact.id == contact_id, Contact.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if not contact:
            raise NotFound("Contact not found")
        conv = (
            await self.db.execute(
                select(Conversation).where(
                    Conversation.org_id == self.scope.organization_id,
                    Conversation.contact_id == contact.id,
                    Conversation.channel == "sms",
                )
            )
        ).scalar_one_or_none()
        autoassigned = False
        if conv is None:
            if not self.scope.can_see(contact.assigned_to):
                raise NotFound("Contact not found")
            conv = Conversation(
                org_id=self.scope.organization_id, contact_id=contact.id, channel="sms"
            )
            if self.scope.viewer.restricts_assigned_data and self.scope.can_see(
                contact.assigned_to
            ):
                conv.assigned_to = self.scope.viewer.assignment_user_id
                autoassigned = True
            self.db.add(conv)
            await self.db.flush()
            await self.db.refresh(conv)
            if autoassigned:
                await audit(
                    self.db,
                    org_id=self.scope.organization_id,
                    actor_user_id=self.scope.user_id,
                    action="conversation_assigned",
                    impersonated=self.scope.impersonating,
                    target_type="conversation",
                    target_id=str(conv.id),
                    meta={
                        "assigned_to": str(self.scope.viewer.assignment_user_id),
                        "autoassigned": True,
                        "contact_id": str(contact.id),
                    },
                )
        if not self.scope.can_see(conv.assigned_to):
            raise NotFound("Conversation not found")
        return conv


class InboundSms:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def receive(
        self,
        *,
        location_id: str,
        from_number: str,
        to_number: str | None,
        body: str,
        provider_message_id: str | None,
    ) -> dict:
        logger.info('inbound_sms.received loc=%s chars=%d pmid=%s', location_id, len(body or ''), provider_message_id)
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.location_id == location_id))
        ).scalar_one_or_none()
        if not tenant:
            logger.warning('inbound_sms.unknown_location loc=%s', location_id)
            raise NotFound("unknown location_id")
        pmid = (provider_message_id or "").strip() or None
        if pmid:
            try:
                dupe = await find_scoped_provider_activity(
                    self.db,
                    org_id=tenant.org_id,
                    kind="sms",
                    direction="inbound",
                    provider_message_id=pmid,
                )
            except ActivityIdentityCollision:
                logger.warning(
                    "inbound_sms.identity_collision org=%s pmid=%s", tenant.org_id, pmid[:16]
                )
                return {"ok": True, "ignored": "provider_identity_collision"}
            if dupe is not None:
                return {"ok": True, "deduped": True}
        phone = from_number
        contact = (
            await self.db.execute(
                select(Contact).where(Contact.org_id == tenant.org_id, Contact.phone == phone)
            )
        ).scalar_one_or_none()
        if contact is None:
            contact = Contact(org_id=tenant.org_id, phone=phone, source="inbound-sms")
            self.db.add(contact)
            await self.db.flush()
        conv = (
            await self.db.execute(
                select(Conversation).where(
                    Conversation.org_id == tenant.org_id,
                    Conversation.contact_id == contact.id,
                    Conversation.channel == "sms",
                )
            )
        ).scalar_one_or_none()
        if conv is None:
            conv = Conversation(org_id=tenant.org_id, contact_id=contact.id, channel="sms")
            self.db.add(conv)
            await self.db.flush()
        body = body or ""
        act = Activity(
            org_id=tenant.org_id,
            conversation_id=conv.id,
            contact_id=contact.id,
            kind="sms",
            direction="inbound",
            body=body,
            actor="contact",
            provider_message_id=pmid,
            meta={"status": "received", "from_number": from_number, "to_number": to_number},
        )
        try:
            async with self.db.begin_nested():
                self.db.add(act)
                await self.db.flush()
        except IntegrityError:
            if not pmid:
                raise
            try:
                dupe = await find_scoped_provider_activity(
                    self.db,
                    org_id=tenant.org_id,
                    kind="sms",
                    direction="inbound",
                    provider_message_id=pmid,
                )
            except ActivityIdentityCollision:
                logger.warning(
                    "inbound_sms.identity_collision_after_race org=%s pmid=%s",
                    tenant.org_id,
                    pmid[:16],
                )
                return {"ok": True, "ignored": "provider_identity_collision"}
            if dupe is not None:
                return {"ok": True, "deduped": True}
            raise
        await self.db.execute(
            update(Conversation)
            .where(Conversation.id == conv.id, Conversation.org_id == tenant.org_id)
            .values(
                last_message_at=datetime.now(timezone.utc),
                last_message_preview=body[:280],
                unread_count=Conversation.unread_count + 1,
            )
        )
        await self.db.flush()
        logger.info(
            "inbound_sms.threaded loc=%s contact=%s chars=%d", location_id, contact.id, len(body)
        )
        try:
            from src.services.client_alerts import notify_client_reply

            await notify_client_reply(
                self.db, org_id=tenant.org_id, contact_id=contact.id, channel="SMS", body=body
            )
        except Exception:
            logger.exception("inbound_sms.client_alert_failed contact=%s", contact.id)
        return {"ok": True, "conversation_id": str(conv.id), "message_id": str(act.id)}
