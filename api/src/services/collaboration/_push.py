from __future__ import annotations
from src.core.config import settings as product_settings
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.user_prefs import UserPref
from src.services import web_push


class PushWorkflows:
    def __init__(self, db: AsyncSession, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    async def _get_or_create_pref(self) -> UserPref:
        pref = (
            await self.db.execute(select(UserPref).where(UserPref.user_id == self.user_id))
        ).scalar_one_or_none()
        if pref is None:
            pref = UserPref(user_id=self.user_id, prefs={})
            self.db.add(pref)
            await self.db.flush()
        return pref

    def _subs(self, pref: UserPref | None) -> list[dict]:
        if pref is None:
            return []
        return list((pref.prefs or {}).get(web_push.SUBSCRIPTIONS_KEY) or [])

    async def subscribe(self, endpoint: str, p256dh: str, auth: str) -> dict[str, Any]:
        pref = await self._get_or_create_pref()
        updated = web_push.upsert_subscription(
            self._subs(pref), {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}
        )
        pref.prefs = {**(pref.prefs or {}), web_push.SUBSCRIPTIONS_KEY: updated}
        await self.db.flush()
        return {"status": "subscribed", "count": len(updated)}

    async def unsubscribe(self, endpoint: str) -> dict[str, Any]:
        pref = (
            await self.db.execute(select(UserPref).where(UserPref.user_id == self.user_id))
        ).scalar_one_or_none()
        if pref is None:
            return {"status": "unsubscribed", "count": 0}
        updated = web_push.remove_subscription(self._subs(pref), endpoint)
        pref.prefs = {**(pref.prefs or {}), web_push.SUBSCRIPTIONS_KEY: updated}
        await self.db.flush()
        return {"status": "unsubscribed", "count": len(updated)}

    async def list(self) -> dict[str, Any]:
        pref = (
            await self.db.execute(select(UserPref).where(UserPref.user_id == self.user_id))
        ).scalar_one_or_none()
        subs = self._subs(pref)
        return {"endpoints": [s.get("endpoint") for s in subs], "count": len(subs)}

    async def test(self) -> dict[str, Any]:
        return await web_push.send_web_push(
            self.db,
            user_ids=[self.user_id],
            title=f"{product_settings.app_name} test",
            body="✅ Web push is working",
            data={"url": "/dashboard/team"},
        )
