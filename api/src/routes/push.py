from __future__ import annotations
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import CurrentUser, get_current_user
from src.routes._http import http_errors
from src.services.collaboration import push as push_app

router = APIRouter(prefix="/push", tags=["push"])


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class SubscribeBody(BaseModel):
    endpoint: str
    keys: PushKeys


class UnsubscribeBody(BaseModel):
    endpoint: str


@router.get("/vapid-public-key")
async def get_vapid_public_key() -> dict:
    return {"public_key": getattr(settings, "vapid_public_key", "") or None}


@router.post("/subscribe")
async def subscribe(
    body: SubscribeBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await push_app(db, user.user_id).subscribe(
            body.endpoint, body.keys.p256dh, body.keys.auth
        )


@router.post("/unsubscribe")
async def unsubscribe(
    body: UnsubscribeBody,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await push_app(db, user.user_id).unsubscribe(body.endpoint)


@router.get("/subscriptions")
async def list_subscriptions(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await push_app(db, user.user_id).list()


@router.post("/test")
async def test_push(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await push_app(db, user.user_id).test()
