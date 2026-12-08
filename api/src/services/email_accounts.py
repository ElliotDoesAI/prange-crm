from __future__ import annotations
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.crypto import reseal_legacy_mailbox_tokens
from src.core.models.email_account import EmailAccount
from src.integrations import google_mail


async def fresh_access_token(db: AsyncSession, acct: EmailAccount) -> str:
    await reseal_legacy_mailbox_tokens(db, acct)
    now = datetime.now(timezone.utc)
    expires_at = acct.token_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    fresh_enough = (
        acct.google_access_token
        and expires_at is not None
        and (expires_at > now + timedelta(seconds=60))
    )
    if fresh_enough:
        return acct.google_access_token
    if "gmail.send" not in (acct.scopes or ""):
        client_id, client_secret = google_mail.calendar_oauth_credentials()
        refreshed = await google_mail.refresh(
            acct.google_refresh_token, client_id=client_id, client_secret=client_secret
        )
    else:
        refreshed = await google_mail.refresh(acct.google_refresh_token)
    access_token = refreshed.get("access_token")
    if not access_token:
        try:
            acct.status = "reconnect_needed"
            await db.flush()
        except Exception:
            pass
        raise HTTPException(status_code=502, detail="failed to refresh Google token")
    acct.google_access_token = access_token
    if refreshed.get("expires_in"):
        acct.token_expires_at = now + timedelta(seconds=int(refreshed["expires_in"]))
    await db.flush()
    return access_token


async def _org_accounts(db: AsyncSession, org_id: uuid.UUID) -> list[EmailAccount]:
    return list(
        (
            await db.execute(
                select(EmailAccount)
                .where(EmailAccount.org_id == org_id)
                .order_by(EmailAccount.created_at.asc())
            )
        )
        .scalars()
        .all()
    )


async def canonical_org_account(
    db: AsyncSession, org_id: uuid.UUID, *, require_scope: str | None = None
) -> EmailAccount | None:
    rows = await _org_accounts(db, org_id)
    if not rows:
        return None
    connected = [r for r in rows if (r.status or "connected") == "connected"]
    pool = connected or rows
    if require_scope:
        scoped = [r for r in pool if require_scope in (r.scopes or "")]
        if scoped:
            return scoped[0]
    return pool[0]


async def member_or_canonical_account(
    db: AsyncSession,
    org_id: uuid.UUID,
    member_email: str | None,
    *,
    require_scope: str | None = None,
) -> EmailAccount | None:
    if member_email:
        for r in await _org_accounts(db, org_id):
            if (r.email or "").lower() == member_email.lower():
                return r
    return await canonical_org_account(db, org_id, require_scope=require_scope)


ORG_EMAIL_SETTINGS_KEY = "email"
ORG_FROM_NAME_KEY = "from_name"


def org_email_from_name(org) -> str | None:
    settings_blob = getattr(org, "settings", None) or {}
    if isinstance(settings_blob, dict):
        email_cfg = settings_blob.get(ORG_EMAIL_SETTINGS_KEY)
        if isinstance(email_cfg, dict):
            name = (email_cfg.get(ORG_FROM_NAME_KEY) or "").strip()
            if name:
                return name
    name = (getattr(org, "name", None) or "").strip()
    return name or None
