from __future__ import annotations
import logging
from datetime import datetime
from typing import Any
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)


class PostizError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)


def is_configured() -> bool:
    return bool(settings.postiz_api_url and settings.postiz_api_key)


POSTIZ_PLATFORM_MAP: dict[str, str] = {
    "facebook": "facebook",
    "instagram": "instagram",
    "instagram-standalone": "instagram",
    "google": "google",
    "gmb": "google",
    "google-business": "google",
    "x": "x",
    "twitter": "x",
    "linkedin": "linkedin",
    "linkedin-page": "linkedin",
    "tiktok": "tiktok",
    "youtube": "youtube",
    "threads": "threads",
    "pinterest": "pinterest",
    "reddit": "reddit",
    "bluesky": "bluesky",
    "mastodon": "mastodon",
}


def normalize_platform(provider_identifier: str | None) -> str:
    key = (provider_identifier or "").strip().lower()
    return POSTIZ_PLATFORM_MAP.get(key, key)


class PostizClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or settings.postiz_api_url).rstrip("/")
        self._api_key = api_key or settings.postiz_api_key
        self._prefix = f"{self._base_url}/api/public/v1"
        self._timeout = timeout
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise PostizError("Postiz API key is not configured")
        return {"Authorization": self._api_key, "Content-Type": "application/json"}

    async def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        url = f"{self._prefix}{path}"
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            r = await client.request(method=method, url=url, headers=self._headers(), json=json)
        if r.status_code == 429:
            raise PostizError("Postiz rate limit exceeded (30 req/hr)", status_code=429)
        if r.status_code >= 400:
            raise PostizError(
                f"postiz.provider_error status={r.status_code}", status_code=r.status_code
            )
        if r.status_code == 204:
            return None
        return r.json()

    async def list_integrations(self) -> list[dict[str, Any]]:
        data = await self._request("GET", "/integrations")
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "integrations" in data:
            return data["integrations"]
        return []

    async def get_integration_by_platform(self, platform: str) -> dict[str, Any] | None:
        target = normalize_platform(platform)
        for integration in await self.list_integrations():
            provider = integration.get("providerIdentifier") or integration.get("provider") or ""
            if normalize_platform(provider) == target:
                return integration
        return None

    async def create_post(
        self,
        content: str,
        channels: list[dict[str, Any]],
        schedule_date: datetime | None = None,
        media_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        post_type = "now" if schedule_date is None else "schedule"
        posts = []
        for ch in channels:
            value_block: dict[str, Any] = {"content": content, "image": media_ids or []}
            posts.append(
                {
                    "integration": {"id": ch["integration_id"]},
                    "value": [value_block],
                    "settings": {"__type": ch.get("platform", "")},
                }
            )
        payload: dict[str, Any] = {"type": post_type, "posts": posts}
        if schedule_date is not None:
            payload["date"] = schedule_date.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return await self._request("POST", "/posts", json=payload)
