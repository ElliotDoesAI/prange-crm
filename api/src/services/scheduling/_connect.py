from __future__ import annotations
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.email_account import EmailAccount
from src.core.models.organization import OrgMember
from src.core.oauth_state import sign, verify
from src.core.scope import Scope
from src.integrations import google_mail
from src.services import calendar_connections as cc
from src.services import calendar_sync_health as sync_health
from src.services._errors import Conflict, ServiceUnavailable
from src.services.email_accounts import fresh_access_token

logger = logging.getLogger(__name__)


@dataclass
class CalendarOption:
    id: str
    summary: str
    primary: bool = False
    writable: bool = False


@dataclass
class ConnectStatus:
    connected: bool
    email: str | None = None
    status: str | None = None
    needs_reconnect: bool = False
    freebusy_scope_granted: bool = False
    connected_at: datetime | None = None
    conflict_calendar_ids: list[str] | None = None
    write_calendar_id: str | None = None
    calendars: list[CalendarOption] = field(default_factory=list)
    oauth_configured: bool = True
    sync_warnings: dict = field(default_factory=dict)


def sign_state(org_id: uuid.UUID, member_user_id: uuid.UUID) -> str:
    return sign("calendar", org_id, member_user_id)


def verify_state(state: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    return verify("calendar", state)


def redirect_uri() -> str:
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/api/v1/calendar-connect/callback"


async def _member_account(
    db: AsyncSession, org_id: uuid.UUID, email: str | None
) -> EmailAccount | None:
    if not email:
        return None
    return (
        (
            await db.execute(
                select(EmailAccount).where(
                    EmailAccount.org_id == org_id, EmailAccount.email == email
                )
            )
        )
        .scalars()
        .first()
    )


async def _list_member_calendars(db: AsyncSession, account: EmailAccount) -> list[CalendarOption]:
    from src.integrations import google_calendar

    try:
        token = await fresh_access_token(db, account)
    except Exception:
        return []
    options: list[CalendarOption] = []
    for entry in await google_calendar.list_calendars(token):
        calendar_id = entry.get("id")
        if not calendar_id:
            continue
        role = entry.get("accessRole")
        options.append(
            CalendarOption(
                id=calendar_id,
                summary=entry.get("summary") or calendar_id,
                primary=bool(entry.get("primary")),
                writable=role in ("owner", "writer"),
            )
        )
    options.sort(key=lambda item: (not item.primary, not item.writable, item.summary.lower()))
    return options


class ConnectWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def status(self) -> ConnectStatus:
        member_id = self.scope.user_id
        org_settings = self.scope.organization.settings or {}
        email = cc.member_connected_email(org_settings, member_id)
        oauth_configured = bool(google_mail.calendar_oauth_credentials()[0])
        sync_warnings = sync_health.member_warnings(org_settings, member_id)
        if not email:
            return ConnectStatus(
                connected=False, oauth_configured=oauth_configured, sync_warnings=sync_warnings
            )
        account = await _member_account(self.db, self.scope.organization_id, email)
        if account is None:
            return ConnectStatus(
                connected=False, oauth_configured=oauth_configured, sync_warnings=sync_warnings
            )
        needs_reconnect = (account.status or "connected") != "connected"
        calendars = await _list_member_calendars(self.db, account) if not needs_reconnect else []
        return ConnectStatus(
            connected=True,
            email=account.email,
            status=account.status,
            needs_reconnect=needs_reconnect,
            freebusy_scope_granted=google_mail.calendar_freebusy_scope_granted(account.scopes),
            connected_at=account.created_at,
            conflict_calendar_ids=cc.member_conflict_calendar_ids(org_settings, member_id),
            write_calendar_id=cc.member_write_calendar_id(org_settings, member_id) or "primary",
            calendars=calendars,
            oauth_configured=oauth_configured,
            sync_warnings=sync_warnings,
        )

    def authorize_url(self) -> str:
        if not google_mail.calendar_oauth_credentials()[0]:
            raise ServiceUnavailable("Google OAuth is not configured")
        state = sign_state(self.scope.organization_id, self.scope.user_id)
        return google_mail.oauth_authorize_url_calendar(state, redirect_uri())

    async def save_config(
        self, *, conflict_calendar_ids: list[str] | None, write_calendar_id: str | None
    ) -> ConnectStatus:
        member_id = self.scope.user_id
        if not cc.member_is_connected(self.scope.organization.settings or {}, member_id):
            raise Conflict("connect a Google calendar first")
        await cc.set_member_calendar_selection(
            self.db,
            org_id=self.scope.organization_id,
            member_user_id=member_id,
            conflict_calendar_ids=conflict_calendar_ids,
            write_calendar_id=write_calendar_id,
        )
        return await self.status()

    async def disconnect(self) -> dict:
        member_id = self.scope.user_id
        email = cc.member_connected_email(self.scope.organization.settings or {}, member_id)
        removed = await cc.remove_member_connection(
            self.db, org_id=self.scope.organization_id, member_user_id=member_id
        )
        await sync_health.clear_member(
            self.db, org_id=self.scope.organization_id, member_user_id=member_id
        )
        deleted_row = False
        account = await _member_account(self.db, self.scope.organization_id, email)
        if account is not None and "gmail.send" not in (account.scopes or ""):
            await self.db.delete(account)
            await self.db.flush()
            deleted_row = True
        return {"ok": True, "disconnected": removed, "account_deleted": deleted_row}


async def complete_oauth(db: AsyncSession, *, code: str, state: str) -> str:
    settings_url = (
        f"{(settings.app_base_url or '').rstrip('/')}/dashboard/settings/calendars?tab=connect"
    )
    verified = verify_state(state)
    if verified is None:
        return f"{settings_url}&calendar=error"
    org_id, member_user_id = verified
    member = (
        await db.execute(
            select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == member_user_id)
        )
    ).scalar_one_or_none()
    if member is None:
        return f"{settings_url}&calendar=error"
    client_id, secret = google_mail.calendar_oauth_credentials()
    try:
        tokens = await google_mail.exchange_code(
            code, redirect_uri(), client_id=client_id, client_secret=secret
        )
    except Exception as exc:
        logger.warning("calendar_connect.exchange_failed %s", type(exc).__name__)
        return f"{settings_url}&calendar=error"
    email = tokens.get("email")
    refresh_token = tokens.get("refresh_token")
    scope = tokens.get("scope")
    if not email or not refresh_token:
        logger.warning(
            "calendar_connect.missing_fields email=%s has_refresh=%s",
            bool(email),
            bool(refresh_token),
        )
        return f"{settings_url}&calendar=error"
    expires_at = None
    if tokens.get("expires_in"):
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(tokens["expires_in"]))
    existing = (
        await db.execute(
            select(EmailAccount).where(EmailAccount.org_id == org_id, EmailAccount.email == email)
        )
    ).scalar_one_or_none()
    if existing is not None and "gmail.send" in (existing.scopes or ""):
        existing.status = "connected"
        await db.flush()
    elif existing is not None:
        existing.google_refresh_token = refresh_token
        existing.google_access_token = tokens.get("access_token")
        existing.token_expires_at = expires_at
        existing.scopes = scope
        existing.status = "connected"
        await db.flush()
    else:
        db.add(
            EmailAccount(
                org_id=org_id,
                email=email,
                google_refresh_token=refresh_token,
                google_access_token=tokens.get("access_token"),
                token_expires_at=expires_at,
                scopes=scope,
                status="connected",
            )
        )
        await db.flush()
    await cc.upsert_member_connection(
        db,
        org_id=org_id,
        member_user_id=member_user_id,
        email=email,
        scopes=scope,
        connected_at=datetime.now(timezone.utc).isoformat(),
    )
    logger.info('calendar_connect.connected org=%s member=%s', org_id, member_user_id)
    return f"{settings_url}&calendar=connected"
