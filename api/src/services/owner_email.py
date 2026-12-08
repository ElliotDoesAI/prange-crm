from __future__ import annotations
import base64
import hashlib
import hmac
import json
import logging
import re
import uuid
from typing import Any
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.integrations import google_mail
from src.services import timeline
from src.services.email_accounts import (
    canonical_org_account,
    fresh_access_token,
    org_email_from_name,
)

SUPPRESSION_SETTINGS_KEY = "email_suppression"


def suppression_list(org_settings: dict | None) -> list[str]:
    raw = (org_settings or {}).get(SUPPRESSION_SETTINGS_KEY)
    if not isinstance(raw, list):
        return []
    return [str(e).strip().lower() for e in raw if str(e).strip()]


def is_suppressed(org_settings: dict | None, email: str) -> bool:
    return (email or "").strip().lower() in suppression_list(org_settings)


async def add_suppression(db: AsyncSession, *, org_id: uuid.UUID, email: str) -> None:
    normalized = (email or "").strip().lower()
    if not normalized:
        return
    await db.execute(
        sa_text(
            "UPDATE crm.organizations SET settings = jsonb_set(COALESCE(settings, '{}'::jsonb), '{"
            + SUPPRESSION_SETTINGS_KEY
            + "}', COALESCE(settings->'"
            + SUPPRESSION_SETTINGS_KEY
            + "', '[]'::jsonb) || to_jsonb(CAST(:email AS text))) WHERE id = :org AND NOT (COALESCE(settings->'"
            + SUPPRESSION_SETTINGS_KEY
            + "', '[]'::jsonb) ? CAST(:email AS text))"
        ),
        {"org": org_id, "email": normalized},
    )


def _sig(payload: str) -> str:
    return hmac.new(
        app_settings.supabase_jwt_secret.encode("utf-8"),
        f"owner-unsub:{payload}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]


def mint_unsubscribe_token(org_id: uuid.UUID, email: str) -> str:
    body = (
        base64.urlsafe_b64encode(
            json.dumps({"o": str(org_id), "e": (email or "").strip().lower()}).encode()
        )
        .decode("ascii")
        .rstrip("=")
    )
    return f"{body}.{_sig(body)}"


def verify_unsubscribe_token(token: str) -> tuple[uuid.UUID, str] | None:
    try:
        body, _, sig = (token or "").rpartition(".")
        if not body or not hmac.compare_digest(sig, _sig(body)):
            return None
        padded = body + "=" * (-len(body) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        return (uuid.UUID(str(data["o"])), str(data["e"]).strip().lower())
    except Exception:
        return None


def unsubscribe_url(org_id: uuid.UUID, email: str) -> str:
    base = (app_settings.public_base_url or "https://example.com").rstrip("/")
    return f"{base}/unsubscribe/{mint_unsubscribe_token(org_id, email)}"
