from hmac import compare_digest
import uuid
from datetime import datetime
from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.activity import Activity
from src.core.models.crm import Conversation
from src.core.permissions import enforce_module
from src.integrations import storage
from src.routes._http import bind_scope, http_errors
from src.services import conversation_sla as sla_svc
from src.services import snippets as snippets_svc
from src.services.customer_engagement import conversations as conversation_app
from src.services.customer_engagement import inbound_sms as inbound_sms_app

router = APIRouter()
webhooks_bridge_router = APIRouter()


class ConversationSummary(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    contact_company: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    channel: str
    last_message_at: datetime | None = None
    last_message_preview: str | None = None
    unread_count: int
    status: str
    starred: bool = False
    assigned_to: uuid.UUID | None = None
    sla_state: str | None = None
    model_config = {"from_attributes": True}


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]
    total: int
    limit: int
    offset: int


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: str | None = None
    body: str
    status: str
    from_number: str | None = None
    to_number: str | None = None
    created_at: datetime
    kind: str
    meta: dict | None = None
    actor: str
    actor_label: str | None = None
    is_suggestion: bool = False
    agent_run_id: str | None = None


class ThreadOut(BaseModel):
    conversation: ConversationSummary
    messages: list[MessageOut]
    has_more: bool = False
    next_before: str | None = None


class SendBody(BaseModel):
    body: str = ""
    channel: str | None = None
    subject: str | None = None
    media_urls: list[str] | None = None
    cc: list[str] | None = None
    bcc: list[str] | None = None
    from_name: str | None = None
    from_account: str | None = None


class InboundSms(BaseModel):
    location_id: str
    from_number: str
    to_number: str | None = None
    body: str
    provider_message_id: str | None = None


class AssignBody(BaseModel):
    assigned_to: uuid.UUID | None = None


class ArchiveBody(BaseModel):
    archived: bool = True


class SlaConfig(BaseModel):
    response_minutes: int | None = None
    enabled: bool | None = None
    warning_ratio: float | None = None


class MediaUploadOut(BaseModel):
    url: str
    content_type: str
    size: int
    is_video: bool = False
    warning: str | None = None


class SuggestionSendBody(BaseModel):
    body: str | None = None


def _summary(
    conv: Conversation, *, sla_state: str | None = None, unread_override: int | None = None
) -> ConversationSummary:
    contact = conv.contact
    return ConversationSummary(
        id=conv.id,
        contact_id=conv.contact_id,
        contact_name=contact.full_name if contact else "Unknown",
        contact_company=contact.company if contact else None,
        contact_phone=contact.phone if contact else None,
        contact_email=contact.email if contact else None,
        channel=conv.channel,
        last_message_at=conv.last_message_at,
        last_message_preview=conv.last_message_preview,
        unread_count=unread_override if unread_override is not None else conv.unread_count,
        status=conv.status,
        starred=bool(getattr(conv, "starred", False)),
        assigned_to=getattr(conv, "assigned_to", None),
        sla_state=sla_state,
    )


def _actor_label(
    actor: str | None,
    meta: dict,
    *,
    user_names: dict[str, str] | None = None,
    contact_name: str | None = None,
) -> str | None:
    if not actor:
        return None
    placed = meta.get("placed_by") if isinstance(meta.get("placed_by"), dict) else {}
    if actor.startswith("user:"):
        uid = actor.split(":", 1)[1]
        name = (user_names or {}).get(uid)
        if not name and isinstance(placed, dict):
            name = placed.get("name")
        return name or "Team member"
    if actor == "agent:voice":
        return "AI voice agent"
    if actor.startswith("agent:"):
        return "Automation"
    if actor == "contact":
        nm = contact_name or (placed.get("name") if isinstance(placed, dict) else None)
        return nm or "Inbound"
    return None


def _message_out(
    act: Activity, *, user_names: dict[str, str] | None = None, contact_name: str | None = None
) -> MessageOut:
    meta = act.meta or {}
    is_suggestion = act.kind == "note" and bool(meta.get("suggestion"))
    return MessageOut(
        id=act.id,
        direction=act.direction,
        body=act.body,
        status=meta.get("status", ""),
        from_number=meta.get("from_number"),
        to_number=meta.get("to_number"),
        created_at=act.created_at,
        kind=act.kind,
        meta=act.meta,
        actor=act.actor,
        actor_label=_actor_label(act.actor, meta, user_names=user_names, contact_name=contact_name),
        is_suggestion=is_suggestion,
        agent_run_id=meta.get("agent_run_id"),
    )


@router.get("/conversations", response_model=ConversationList)
async def list_conversations(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    view: str | None = Query(default=None),
    view_id: str | None = Query(default=None),
    assigned_to: uuid.UUID | None = Query(default=None),
    tag: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    direction: str | None = Query(default=None),
    search: str | None = Query(default=None),
    overdue: bool | None = Query(default=None),
    scope: str | None = Query(default=None),
    archived: bool = Query(default=False),
    sort: str = Query(default="newest"),
    unread_only: bool = Query(default=False),
) -> ConversationList:
    with http_errors():
        page = await conversation_app(bind_scope(db, org)).list(
            limit=limit,
            offset=offset,
            view=view,
            view_id=view_id,
            assigned_to=assigned_to,
            tag=tag,
            channel=channel,
            direction=direction,
            search=search,
            overdue=overdue,
            scope=scope,
            archived=archived,
            sort=sort,
            unread_only=unread_only,
        )
    return ConversationList(
        conversations=[
            _summary(
                conv,
                sla_state=page.sla_states.get(conv.id),
                unread_override=page.unread_by_contact.get(conv.contact_id),
            )
            for conv in page.conversations
        ],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get("/conversations/views")
async def list_inbox_views(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    with http_errors():
        return await conversation_app(bind_scope(db, org)).list_views()


@router.put("/conversations/views")
async def replace_inbox_views(
    payload: list[dict] = Body(...),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await conversation_app(bind_scope(db, org)).replace_views(payload)


@router.get("/conversations/snippets")
async def list_snippets(org: OrgContext = Depends(get_current_org)) -> list[dict]:
    return snippets_svc.stored_snippets((org.org.settings or {}).get("snippets"))


@router.put("/conversations/snippets")
async def replace_snippets(
    payload: list[dict] = Body(...),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await conversation_app(bind_scope(db, org)).replace_snippets(payload)


@router.get("/conversations/views/counts")
async def inbox_view_counts(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await conversation_app(bind_scope(db, org)).view_counts()


@router.post("/conversations/{conversation_id}/star", response_model=ConversationSummary)
async def star_conversation(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).set_starred(conversation_id, True)
    return _summary(conv)


@router.delete("/conversations/{conversation_id}/star", response_model=ConversationSummary)
async def unstar_conversation(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).set_starred(conversation_id, False)
    return _summary(conv)


@router.post("/conversations/{conversation_id}/read", response_model=ConversationSummary)
async def mark_read(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).mark_read(conversation_id)
    return _summary(conv)


@router.post("/conversations/{conversation_id}/unread", response_model=ConversationSummary)
async def mark_unread(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).mark_unread(conversation_id)
    return _summary(conv)


@router.post("/conversations/{conversation_id}/assign", response_model=ConversationSummary)
async def assign_conversation(
    conversation_id: uuid.UUID,
    payload: AssignBody = Body(default_factory=AssignBody),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).assign(
            conversation_id, payload.assigned_to
        )
    return _summary(conv)


@router.post("/conversations/{conversation_id}/archive", response_model=ConversationSummary)
async def archive_conversation(
    conversation_id: uuid.UUID,
    payload: ArchiveBody = Body(default_factory=ArchiveBody),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).archive(
            conversation_id, payload.archived
        )
    return _summary(conv)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def list_thread_messages(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
    before: str | None = Query(default=None, max_length=67),
) -> list[MessageOut]:
    with http_errors():
        bundle = await conversation_app(bind_scope(db, org)).list_messages(
            conversation_id, limit=limit, before=before
        )
    return [
        _message_out(act, user_names=bundle.user_names, contact_name=bundle.contact_name)
        for act in bundle.activities
    ]


@router.get("/conversations/sla", response_model=SlaConfig)
async def get_sla_config(org: OrgContext = Depends(get_current_org)) -> SlaConfig:
    cfg = sla_svc.parse_sla_config(org.org.settings or {})
    return SlaConfig(**cfg)


@router.get("/conversations/overdue/count")
async def overdue_count(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        count = await conversation_app(bind_scope(db, org)).overdue_count()
    return {"count": count}


@router.get("/conversations/{conversation_id}", response_model=ThreadOut)
async def get_thread(
    conversation_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
    before: str | None = Query(default=None, max_length=67),
) -> ThreadOut:
    with http_errors():
        bundle = await conversation_app(bind_scope(db, org)).get_thread(
            conversation_id, limit=limit, before=before
        )
    return ThreadOut(
        conversation=_summary(bundle.conversation),
        messages=[
            _message_out(act, user_names=bundle.user_names, contact_name=bundle.contact_name)
            for act in bundle.activities
        ],
        has_more=bundle.has_more,
        next_before=bundle.next_before,
    )


@router.post("/conversations/media", response_model=MediaUploadOut)
async def upload_media(
    file: UploadFile = File(...), org: OrgContext = Depends(get_current_org)
) -> MediaUploadOut:
    if not storage.is_configured():
        raise HTTPException(status_code=503, detail="media storage not configured")
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type not in storage.ALLOWED_MMS_MIME:
        raise HTTPException(
            status_code=415,
            detail=f"unsupported media type '{content_type}'; carriers deliver "
            + ", ".join(sorted(storage.ALLOWED_MMS_MIME)),
        )
    data = await file.read(storage.MAX_MMS_BYTES + 1)
    if len(data) > storage.MAX_MMS_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"file exceeds the {storage.MAX_MMS_BYTES} byte MMS ceiling (Telnyx max ~3.5 MB; carriers often clamp lower). For video, host it and send the link in the message body.",
        )
    res = await storage.upload_mms_media(
        org_id=str(org.org.id), data=data, content_type=content_type, filename=file.filename
    )
    if not res.get("ok"):
        raise HTTPException(status_code=502, detail=res.get("error") or "upload failed")
    is_video = content_type.startswith("video/")
    warning = None
    if is_video and res["size"] > 1000000:
        warning = "video is large for MMS - many carriers may not deliver it; consider a short clip under ~1 MB or a hosted link in the message body"
    return MediaUploadOut(
        url=res["url"],
        content_type=res["content_type"],
        size=res["size"],
        is_video=is_video,
        warning=warning,
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: SendBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> MessageOut:
    with http_errors():
        act = await conversation_app(bind_scope(db, org)).send_message(
            conversation_id,
            body=payload.body,
            channel=payload.channel,
            subject=payload.subject,
            media_urls=payload.media_urls,
            cc=payload.cc,
            bcc=payload.bcc,
            from_account=payload.from_account,
        )
    return _message_out(act)


@router.post(
    "/contacts/{contact_id}/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def open_conversation(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    with http_errors():
        conv = await conversation_app(bind_scope(db, org)).open(contact_id)
    return _summary(conv)


@webhooks_bridge_router.post("/webhooks/inbound-sms")
async def inbound_sms(
    payload: InboundSms,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    expected = settings.bridge_crm_shared_secret or ""
    if not expected or not compare_digest((x_crm_secret or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="bad shared secret")
    with http_errors():
        return await inbound_sms_app(db).receive(
            location_id=payload.location_id,
            from_number=payload.from_number,
            to_number=payload.to_number,
            body=payload.body,
            provider_message_id=payload.provider_message_id,
        )


enforce_module(router, "conversations")
