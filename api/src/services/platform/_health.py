from __future__ import annotations
from typing import Any, Awaitable, cast
from redis.asyncio import from_url
from sqlalchemy import text
from src.core.config import settings
from src.core.database import get_async_engine


class HealthProbes:
    async def database(self) -> dict[str, str | bool]:
        try:
            async with get_async_engine().connect() as conn:
                await conn.execute(text("select 1"))
            return {"status": "ok"}
        except Exception as exc:
            return {"status": "error", "detail": str(exc)}

    async def redis(self) -> dict[str, str | bool]:
        redis_client = from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
        try:
            await cast(Awaitable[bool], redis_client.ping())
            return {"status": "ok"}
        except Exception as exc:
            return {"status": "error", "detail": str(exc)}
        finally:
            await redis_client.aclose()

    async def readiness_checks(self) -> dict[str, dict[str, Any]]:
        return {"database": await self.database(), "redis": await self.redis()}
