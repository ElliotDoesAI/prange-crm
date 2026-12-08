from __future__ import annotations
import uuid
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.dependencies import CurrentUser, get_current_user, get_db_user_scoped
from src.integrations import storage
from src.routes._http import http_errors
from src.routes._multipart import FileTooLargeError, MalformedMultipartError, read_capped_file_part
from src.services._errors import NotFound
from src.services.collaboration import team as team_app
from src.services.team_chat import resolve_team_org

router = APIRouter(prefix="/team", tags=["Team Chat"])


async def get_team_org(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db_user_scoped)
) -> uuid.UUID:
    org_id = await resolve_team_org(db, user.user_id)
    if org_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Team chat is available to workspace staff.",
        )
    return org_id


def _principal(user: CurrentUser) -> str:
    return f"user:{user.user_id}"


def _display_name(user: CurrentUser) -> str:
    if user.email:
        return user.email
    return f"user:{str(user.user_id)[:8]}"


class ChannelCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    display_name: str | None = None
    description: str | None = None
    is_private: bool = False


class ChannelUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    is_archived: bool | None = None
    category: Literal["channels", "notifications"] | None = None
    sort_order: int | None = Field(default=None, ge=0)

    @field_validator("sort_order", mode="before")
    @classmethod
    def _nonnegative_int(cls, v: object) -> int | None:
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError("sort_order must be a nonnegative integer")
        return v


class MessageCreate(BaseModel):
    body: str | None = None
    attachments: list[dict] | None = None
    thread_root_id: uuid.UUID | None = None


class MessageEdit(BaseModel):
    body: str


class ReactionBody(BaseModel):
    emoji: str = Field(..., min_length=1, max_length=64)


class ReadBody(BaseModel):
    seq: int = Field(..., ge=0)


class DmCreate(BaseModel):
    user_id: uuid.UUID


class MuteBody(BaseModel):
    muted: bool = True


@router.get("/channels")
async def list_channels(
    include_archived: bool = Query(False),
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).list_channels(
            include_archived=include_archived, principal=_principal(user)
        )


@router.post("/channels", status_code=201)
async def create_channel(
    body: ChannelCreate,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).create_channel(
            name=body.name,
            display_name=body.display_name,
            description=body.description,
            is_private=body.is_private,
            principal=_principal(user),
        )


@router.patch("/channels/{channel_id}")
async def update_channel(
    channel_id: uuid.UUID,
    body: ChannelUpdate,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).update_channel(
            channel_id,
            display_name=body.display_name,
            description=body.description,
            is_archived=body.is_archived,
            category=body.category,
            sort_order=body.sort_order,
            principal=_principal(user),
            user_id=user.user_id,
        )


@router.get("/context")
async def team_context(
    user: CurrentUser = Depends(get_current_user), team_org: uuid.UUID = Depends(get_team_org)
):
    return {
        "user_id": str(user.user_id),
        "principal": _principal(user),
        "team_org_id": str(team_org),
    }


@router.delete("/channels/{channel_id}")
async def delete_channel(
    channel_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).delete_channel(channel_id, user_id=user.user_id)


@router.get("/channels/{channel_id}/messages")
async def list_messages(
    channel_id: uuid.UUID,
    after_seq: int | None = Query(None, description="return messages with seq > this (polling)"),
    before_seq: int | None = Query(None, description="paginate older: seq < this"),
    thread_root_id: uuid.UUID | None = Query(None),
    include_replies: bool = Query(False),
    limit: int = Query(60, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).list_messages(
            channel_id,
            after_seq=after_seq,
            before_seq=before_seq,
            thread_root_id=thread_root_id,
            include_replies=include_replies,
            limit=limit,
            principal=_principal(user),
        )


@router.post("/channels/{channel_id}/messages", status_code=201)
async def create_message(
    channel_id: uuid.UUID,
    body: MessageCreate,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).create_message(
            channel_id,
            body=body.body,
            attachments=body.attachments,
            thread_root_id=body.thread_root_id,
            principal=_principal(user),
            display_name=_display_name(user),
            user_id=user.user_id,
        )


@router.patch("/messages/{message_id}")
async def edit_message(
    message_id: uuid.UUID,
    body: MessageEdit,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).edit_message(
            message_id, body=body.body, principal=_principal(user)
        )


@router.delete("/messages/{message_id}", status_code=204)
async def delete_message(
    message_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        await team_app(db, team_org).delete_message(message_id, principal=_principal(user))


@router.post("/messages/{message_id}/reactions", status_code=201)
async def add_reaction(
    message_id: uuid.UUID,
    body: ReactionBody,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).add_reaction(
            message_id, emoji=body.emoji, principal=_principal(user)
        )


@router.delete("/messages/{message_id}/reactions/{emoji}", status_code=204)
async def remove_reaction(
    message_id: uuid.UUID,
    emoji: str,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        await team_app(db, team_org).remove_reaction(
            message_id, emoji=emoji, principal=_principal(user)
        )


@router.post("/channels/{channel_id}/read")
async def mark_read(
    channel_id: uuid.UUID,
    body: ReadBody,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).mark_read(
            channel_id, seq=body.seq, principal=_principal(user)
        )


@router.get("/search")
async def search_messages(
    q: str = Query(..., min_length=1),
    limit: int = Query(40, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).search(q, limit=limit, principal=_principal(user))


@router.get("/directory")
async def directory(
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).directory(principal=_principal(user))


@router.post("/dms", status_code=201)
async def create_dm(
    body: DmCreate,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).create_dm(
            user_id=body.user_id, principal=_principal(user)
        )


@router.get("/dms")
async def list_dms(
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).list_dms(principal=_principal(user))


@router.post("/channels/{channel_id}/upload", status_code=201)
async def upload_attachment(
    channel_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):

    def _too_large() -> HTTPException:
        return HTTPException(
            status_code=400, detail=f"file exceeds the {storage.MAX_CHAT_BYTES} byte upload cap"
        )

    cl = request.headers.get("content-length", "")
    if cl.isdigit() and int(cl) > storage.MAX_CHAT_BYTES:
        raise _too_large()
    try:
        part = await read_capped_file_part(request, cap=storage.MAX_CHAT_BYTES)
    except FileTooLargeError:
        raise _too_large()
    except MalformedMultipartError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with http_errors():
        return await team_app(db, team_org).upload_attachment(
            channel_id, data=part.data, filename=part.filename, principal=_principal(user)
        )


@router.get("/attachments/{attachment_id}")
async def download_attachment(
    attachment_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        att = await team_app(db, team_org).get_attachment(attachment_id, principal=_principal(user))
        fetched = await storage.fetch_chat_file(bucket=att["bucket"], path=att["object_path"])
        if not fetched.get("ok"):
            raise NotFound("attachment not found")
    return Response(
        content=fetched["data"],
        media_type=att["content_type"] or fetched.get("content_type") or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=31536000"},
    )


@router.post("/channels/{channel_id}/mute")
async def set_mute(
    channel_id: uuid.UUID,
    body: MuteBody,
    user: CurrentUser = Depends(get_current_user),
    team_org: uuid.UUID = Depends(get_team_org),
    db: AsyncSession = Depends(get_db_user_scoped),
):
    with http_errors():
        return await team_app(db, team_org).set_mute(
            channel_id, muted=body.muted, principal=_principal(user)
        )
