from __future__ import annotations
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from src.core.config import settings

STATE_TTL_SECONDS = 3600
PURPOSE_MAILBOX = "gmail_mailbox"
PURPOSE_CALENDAR = "calendar"
PURPOSE_CONNECTOR = "connector_oauth"


def _signing_key() -> str:
    return settings.supabase_jwt_secret


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def sign(purpose: str, org_id: uuid.UUID, member_user_id: uuid.UUID) -> str:
    payload = {
        "p": purpose,
        "o": str(org_id),
        "m": str(member_user_id),
        "t": int(time.time()),
        "n": secrets.token_hex(16),
    }
    body = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        _signing_key().encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{body}.{signature}"


def verify(purpose: str, state: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    try:
        if not isinstance(purpose, str) or not isinstance(state, str):
            return None
        body, signature = state.split(".", 1)
        if not body or not signature:
            return None
        expected = hmac.new(
            _signing_key().encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_b64u_decode(body))
        if payload.get("p") != purpose:
            return None
        nonce = payload["n"]
        if not isinstance(nonce, str) or not nonce:
            return None
        issued = int(payload["t"])
        if time.time() - issued > STATE_TTL_SECONDS:
            return None
        return (uuid.UUID(payload["o"]), uuid.UUID(payload["m"]))
    except Exception:
        return None


def sign_connector(org_id: uuid.UUID, provider: str) -> str:
    payload = {
        "p": PURPOSE_CONNECTOR,
        "o": str(org_id),
        "v": provider,
        "t": int(time.time()),
        "n": secrets.token_hex(16),
    }
    body = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        _signing_key().encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{body}.{signature}"


def verify_connector(state: str, provider: str) -> uuid.UUID | None:
    try:
        if not isinstance(state, str) or not isinstance(provider, str):
            return None
        body, signature = state.split(".", 1)
        if not body or not signature:
            return None
        expected = hmac.new(
            _signing_key().encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_b64u_decode(body))
        if payload.get("p") != PURPOSE_CONNECTOR:
            return None
        claimed = payload.get("v")
        if not isinstance(claimed, str):
            return None
        if claimed.strip().lower() != provider.strip().lower():
            return None
        nonce = payload["n"]
        if not isinstance(nonce, str) or not nonce:
            return None
        issued = int(payload["t"])
        if time.time() - issued > STATE_TTL_SECONDS:
            return None
        return uuid.UUID(payload["o"])
    except Exception:
        return None
