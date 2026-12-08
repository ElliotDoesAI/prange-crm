from __future__ import annotations
from datetime import UTC, datetime
from typing import Any
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from src.core.models.seams import DeviceToken
from src.core.scope import Scope
from src.services._errors import Conflict

_TOKEN_UNIQUE = "uq_crm_device_tokens_token"


class DeviceTokenWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def register(self, expo_push_token: str, platform: str) -> dict[str, Any]:
        existing = (
            await self.db.execute(
                select(DeviceToken).where(
                    DeviceToken.expo_push_token == expo_push_token,
                    DeviceToken.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.user_id = self.scope.user_id
            existing.platform = platform
            existing.last_seen = datetime.now(UTC)
            await self.db.flush()
            return {"status": "updated", "id": str(existing.id)}
        row = DeviceToken(
            org_id=self.scope.organization_id,
            user_id=self.scope.user_id,
            expo_push_token=expo_push_token,
            platform=platform,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(row)
                await self.db.flush()
        except IntegrityError as exc:
            orig = getattr(exc, "orig", None)
            if _TOKEN_UNIQUE not in str(orig or exc):
                raise
            raise Conflict("token_bound_elsewhere") from exc
        return {"status": "registered", "id": str(row.id)}

    async def unregister(self, expo_push_token: str) -> None:
        await self.db.execute(
            delete(DeviceToken).where(
                DeviceToken.expo_push_token == expo_push_token,
                DeviceToken.org_id == self.scope.organization_id,
            )
        )
        await self.db.flush()
