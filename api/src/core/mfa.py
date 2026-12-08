from __future__ import annotations
import logging
import time
import uuid
from dataclasses import dataclass
import httpx
from fastapi import HTTPException, status
from jose import JWTError, jwt

logger = logging.getLogger(__name__)
MFA_REQUIRED_DETAIL = "mfa_required"
MFA_CACHE_TTL_SECONDS = 300
_MFA_CACHE_MAX_ENTRIES = 5000
_factor_cache: dict[str, tuple[bool, float]] = {}


@dataclass
class AuthorizedUser:
    user_id: uuid.UUID
    email: str | None = None


class FactorLookupUnavailable(Exception):
    pass


def mfa_gate_decision(aal: object, has_verified_totp: bool) -> tuple[bool, str]:
    if aal == "aal2":
        return (True, "")
    if aal is None:
        return (True, "")
    if aal != "aal1":
        return (False, "Invalid token")
    if has_verified_totp:
        return (False, MFA_REQUIRED_DETAIL)
    return (True, "")


def _parse_factors_payload(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    factors: list = []
    for key in ("totp", "phone", "webauthn"):
        group = data.get(key)
        if isinstance(group, list):
            factors.extend(group)
    if isinstance(data.get("factors"), list):
        factors.extend(data["factors"])
    for factor in factors:
        if not isinstance(factor, dict):
            continue
        if factor.get("factor_type") == "totp" and factor.get("status") == "verified":
            return True
    return False


async def _fetch_verified_totp(user_id: str, base_url: str, service_key: str) -> bool:
    url = f"{base_url.rstrip('/')}/auth/v1/admin/users/{user_id}/factors"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as http:
        resp = await http.get(url, headers=headers)
    if resp.status_code == 404:
        return False
    if resp.status_code >= 400:
        raise FactorLookupUnavailable(f"GoTrue factors lookup HTTP {resp.status_code}")
    try:
        return _parse_factors_payload(resp.json())
    except ValueError as exc:
        raise FactorLookupUnavailable("GoTrue factors lookup unreadable") from exc


def _cache_get(user_id: str) -> tuple[bool | None, bool | None]:
    hit = _factor_cache.get(user_id)
    if hit is None:
        return (None, None)
    value, refresh_after = hit
    if refresh_after > time.monotonic():
        return (value, value)
    return (None, value)


def _cache_put(user_id: str, value: bool) -> None:
    if len(_factor_cache) >= _MFA_CACHE_MAX_ENTRIES:
        oldest = min(_factor_cache, key=lambda k: _factor_cache[k][1])
        del _factor_cache[oldest]
    _factor_cache[user_id] = (value, time.monotonic() + MFA_CACHE_TTL_SECONDS)


async def has_verified_totp_factor(user_id: str, _settings=None, _fetcher=None) -> bool:
    fresh, stale = _cache_get(user_id)
    if fresh is not None:
        return fresh
    if _settings is None:
        from src.core.config import settings as _settings
    base_url = (_settings.supabase_url or "").strip()
    service_key = (
        _settings.supabase_service_role_key.get_secret_value()
        if hasattr(_settings.supabase_service_role_key, "get_secret_value")
        else _settings.supabase_service_role_key or ""
    )
    if not base_url or not service_key:
        logger.warning("auth.mfa_lookup_unconfigured")
        if stale is True:
            return stale
        raise FactorLookupUnavailable("MFA factor lookup is not configured")
    try:
        value = await (
            _fetcher(user_id)
            if _fetcher is not None
            else _fetch_verified_totp(user_id, base_url, service_key)
        )
    except FactorLookupUnavailable:
        if stale is True:
            logger.warning("auth.mfa_lookup_stale user_id=%s", user_id)
            return stale
        logger.warning("auth.mfa_lookup_failed user_id=%s", user_id)
        raise
    except Exception as exc:
        if stale is True:
            logger.warning("auth.mfa_lookup_stale user_id=%s err=%s", user_id, type(exc).__name__)
            return stale
        logger.warning("auth.mfa_lookup_failed user_id=%s err=%s", user_id, type(exc).__name__)
        raise FactorLookupUnavailable("MFA factor lookup failed") from exc
    _cache_put(user_id, value)
    return value


async def authorize_token(
    token: str, secret: str, lookup=has_verified_totp_factor
) -> AuthorizedUser:
    if len(secret or "") < 32:
        raise HTTPException(503, detail="Authentication is not configured")
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={"require_exp": True},
        )
    except JWTError as exc:
        logger.warning("auth.jwt_rejected %s", str(exc)[:200])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject"
        )
    try:
        user_id = uuid.UUID(sub)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    aal = payload.get("aal")
    if aal == "aal2":
        return AuthorizedUser(user_id=user_id, email=payload.get("email"))
    if aal != "aal1":
        logger.warning("auth.jwt_bad_aal %s", str(aal)[:40])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        has_factor = await lookup(str(user_id))
    except FactorLookupUnavailable:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MFA_REQUIRED_DETAIL,
            headers={"WWW-Authenticate": "Bearer"},
        )
    allowed, detail = mfa_gate_decision(aal, has_factor)
    if not allowed:
        logger.warning("auth.mfa_required user_id=%s", user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthorizedUser(user_id=user_id, email=payload.get("email"))


def clear_factor_cache() -> None:
    _factor_cache.clear()
