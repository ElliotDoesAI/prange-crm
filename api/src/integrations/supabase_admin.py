from __future__ import annotations
import logging
import secrets
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)


def _admin_base() -> str:
    return f"{(settings.supabase_url or '').rstrip('/')}/auth/v1"


def _headers() -> dict[str, str]:
    key = settings.supabase_service_role_key or ""
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def is_configured() -> bool:
    return bool(settings.supabase_url and settings.supabase_service_role_key)


async def create_user(email: str, password: str | None = None) -> dict:
    url = f"{_admin_base()}/admin/users"
    payload = {
        "email": email,
        "password": password or secrets.token_urlsafe(24),
        "email_confirm": True,
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
        resp = await http.post(url, json=payload, headers=_headers())
    if resp.status_code < 400:
        data = resp.json() if resp.content else {}
        user_id = data.get("id")
        return {"id": user_id, "created": True, "already_exists": False}
    text = resp.text or ""
    if resp.status_code in (409, 422) and ("already" in text.lower() or "exist" in text.lower()):
        return {"id": None, "created": False, "already_exists": True}
    logger.warning("supabase_admin.http status=%s", resp.status_code)
    raise RuntimeError(f"supabase create_user failed ({resp.status_code})")


async def generate_link(
    *, email: str, link_type: str, redirect_to: str | None = None
) -> str | None:
    url = f"{_admin_base()}/admin/generate_link"
    payload: dict = {"type": link_type, "email": email}
    if redirect_to:
        payload["redirect_to"] = redirect_to
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(url, json=payload, headers=_headers())
        if resp.status_code >= 400:
            logger.warning("supabase_admin.http status=%s", resp.status_code)
            return None
        data = resp.json() if resp.content else {}
        link = data.get("action_link")
        if not link:
            props = data.get("properties") or {}
            link = props.get("action_link")
        return link
    except Exception as exc:
        logger.warning("supabase_admin.generate_link.error %s", type(exc).__name__)
        return None


async def invite_link(email: str, redirect_to: str | None = None) -> str | None:
    return await generate_link(email=email, link_type="invite", redirect_to=redirect_to)


async def recovery_link(email: str, redirect_to: str | None = None) -> str | None:
    return await generate_link(email=email, link_type="recovery", redirect_to=redirect_to)
