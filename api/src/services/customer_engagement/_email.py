from __future__ import annotations
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity
from src.core.models.crm import Contact, Conversation
from src.core.models.email_account import EmailAccount
from src.core.models.organization import OrgMember
from src.core.oauth_state import sign, verify
from src.core.scope import Scope
from src.integrations import google_mail
from src.services._errors import BadGateway, BadRequest, Conflict
from src.services.custom_values import apply_custom_values, resolve_custom_values
from src.services.email_accounts import (
    canonical_org_account,
    fresh_access_token,
    org_email_from_name,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailAccountView:
    id: str
    email: str
    status: str
    connected_at: datetime | None
    from_name: str | None


@dataclass(frozen=True, slots=True)
class SendResult:
    status: str
    message_id: str | None


def render_contact_tokens(text: str, contact: Contact) -> str:
    if not text or "{{" not in text:
        return text
    full = (getattr(contact, "full_name", "") or "").strip()
    first = ((contact.first_name or "") or (full.split(" ")[0] if full else "")).strip()
    last = (contact.last_name or "").strip()
    repl = {
        "contact.first_name": first,
        "first_name": first,
        "contact.last_name": last,
        "last_name": last,
        "contact.name": full,
        "name": full,
        "contact.full_name": full,
        "contact.email": contact.email or "",
        "email": contact.email or "",
        "contact.phone": contact.phone or "",
        "phone": contact.phone or "",
        "contact.company": contact.company or "",
        "company": contact.company or "",
    }

    def _sub(match: re.Match[str]) -> str:
        return repl.get(match.group(1).strip(), match.group(0))

    return re.sub("\\{\\{\\s*([\\w.]+)\\s*\\}\\}", _sub, text)


def _account_view(acct: EmailAccount, from_name: str | None) -> EmailAccountView:
    return EmailAccountView(
        id=str(acct.id),
        email=acct.email,
        status=acct.status,
        connected_at=acct.created_at,
        from_name=from_name,
    )


def _clean_addresses(addrs: list[str] | None) -> list[str]:
    seen: list[str] = []
    for raw in addrs or []:
        addr = (raw or "").strip()
        if addr and addr not in seen:
            seen.append(addr)
    return seen


async def _thread_outbound_email(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    from_email: str,
    to: str,
    subject: str,
    body: str,
    status: str,
    message_id: str | None,
) -> None:
    try:
        contact = (
            await db.execute(select(Contact).where(Contact.org_id == org_id, Contact.email == to))
        ).scalar_one_or_none()
        if contact is None:
            return
        conv = (
            await db.execute(
                select(Conversation).where(
                    Conversation.org_id == org_id,
                    Conversation.contact_id == contact.id,
                    Conversation.channel == "email",
                )
            )
        ).scalar_one_or_none()
        if conv is None:
            conv = Conversation(org_id=org_id, contact_id=contact.id, channel="email")
            db.add(conv)
            await db.flush()
        preview = (subject + " - " + body)[:280] if subject else body[:280]
        db.add(
            Activity(
                org_id=org_id,
                conversation_id=conv.id,
                contact_id=contact.id,
                kind="email",
                direction="outbound",
                body=body,
                actor="system",
                provider_message_id=message_id,
                meta={
                    "status": status,
                    "subject": subject,
                    "from_email": from_email,
                    "to_email": to,
                },
            )
        )
        conv.last_message_at = datetime.now(timezone.utc)
        conv.last_message_preview = preview
        await db.flush()
    except Exception as exc:
        logger.warning("email.thread_outbound_failed %s", type(exc).__name__)


async def send_email_in_conversation(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    conv: Conversation,
    contact: Contact,
    body: str,
    actor: str,
    subject: str | None = None,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    from_name: str | None = None,
    from_account: str | None = None,
) -> Activity:
    if not contact.email:
        raise BadRequest("contact has no email address")
    canonical = await canonical_org_account(db, org_id, require_scope="gmail.send")
    if not canonical:
        raise Conflict("no email account connected - connect one first")
    acct = canonical
    if from_account and from_account != canonical.email:
        chosen = (
            (
                await db.execute(
                    select(EmailAccount).where(
                        EmailAccount.org_id == org_id, EmailAccount.email == from_account
                    )
                )
            )
            .scalars()
            .first()
        )
        if chosen and "gmail.send" in (chosen.scopes or ""):
            acct = chosen
    access_token = await fresh_access_token(db, acct)
    allow_thread = acct.id == canonical.id
    last_inbound = (
        await db.execute(
            select(Activity)
            .where(
                Activity.org_id == org_id,
                Activity.conversation_id == conv.id,
                Activity.kind == "email",
                Activity.direction == "inbound",
            )
            .order_by(Activity.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    in_reply_to = thread_id = None
    subject = (subject or "").strip()
    if last_inbound and last_inbound.meta:
        mid_hdr = last_inbound.meta.get("message_id_header") or ""
        is_calendar = "calendar-" in mid_hdr and "google.com" in mid_hdr
        if not is_calendar and allow_thread:
            in_reply_to = mid_hdr or None
            thread_id = last_inbound.meta.get("thread_id")
            if not subject:
                prev = (last_inbound.meta.get("subject") or "").strip()
                if prev:
                    subject = prev if prev.lower().startswith("re:") else f"Re: {prev}"
    if not subject:
        subject = "Message from your rep"
    cvs = await resolve_custom_values(db, org_id)
    body = apply_custom_values(render_contact_tokens(body, contact), cvs)
    subject = apply_custom_values(render_contact_tokens(subject, contact), cvs)
    cc_list = _clean_addresses(cc)
    bcc_list = _clean_addresses(bcc)
    result = await google_mail.send_email(
        from_email=acct.email,
        access_token=access_token,
        to=contact.email,
        subject=subject,
        body_text=body,
        in_reply_to=in_reply_to,
        thread_id=thread_id,
        cc=", ".join(cc_list) or None,
        bcc=", ".join(bcc_list) or None,
        from_name=from_name,
    )
    logger.info('email.send_in_conversation org=%s conv=%s contact=%s status=%s mid=%s', org_id, conv.id, contact.id, result.get('status', 'failed'), result.get('message_id'))
    if result.get("status") != "sent":
        logger.warning('email.send_in_conversation.not_sent org=%s conv=%s contact=%s status=%s mid=%s', org_id, conv.id, contact.id, result.get('status', 'failed'), result.get('message_id'))
        raise BadGateway("email was not sent")
    act = Activity(
        org_id=org_id,
        conversation_id=conv.id,
        contact_id=contact.id,
        kind="email",
        direction="outbound",
        body=body,
        actor=actor,
        provider_message_id=result.get("message_id"),
        meta={
            "status": result.get("status", "failed"),
            "subject": subject,
            "from_email": acct.email,
            "to_email": contact.email,
            "cc": cc_list or None,
            "bcc": bcc_list or None,
            "thread_id": result.get("thread_id") or thread_id,
            "message_id_header": in_reply_to,
        },
    )
    db.add(act)
    conv.last_message_at = datetime.now(timezone.utc)
    conv.last_message_preview = f"{subject} - {body}"[:280]
    await db.flush()
    return act


class EmailOAuth:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def connect_url(*, org_id: uuid.UUID, member_user_id: uuid.UUID, redirect_uri: str) -> str:
        state = sign("gmail_mailbox", org_id, member_user_id)
        return google_mail.oauth_authorize_url_mailbox(state, redirect_uri)

    async def complete(self, *, code: str, state: str, redirect_uri: str) -> str:
        verified = verify("gmail_mailbox", state)
        if verified is None:
            return "error"
        org_id, member_user_id = verified
        member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == org_id, OrgMember.user_id == member_user_id
                )
            )
        ).scalar_one_or_none()
        if member is None:
            return "error"
        try:
            tokens = await google_mail.exchange_code(code, redirect_uri)
        except Exception as exc:
            logger.warning("email.oauth_callback.exchange_failed %s", type(exc).__name__)
            return "error"
        email = tokens.get("email")
        refresh_token = tokens.get("refresh_token")
        if not email or not refresh_token:
            logger.warning(
                "email.oauth_callback.missing_fields email=%s has_refresh=%s",
                bool(email),
                bool(refresh_token),
            )
            return "error"
        expires_at = None
        if tokens.get("expires_in"):
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(tokens["expires_in"]))
        existing = (
            await self.db.execute(
                select(EmailAccount).where(
                    EmailAccount.org_id == org_id, EmailAccount.email == email
                )
            )
        ).scalar_one_or_none()
        if existing:
            existing.google_refresh_token = refresh_token
            existing.google_access_token = tokens.get("access_token")
            existing.token_expires_at = expires_at
            existing.scopes = tokens.get("scope")
            existing.status = "connected"
        else:
            self.db.add(
                EmailAccount(
                    org_id=org_id,
                    email=email,
                    google_refresh_token=refresh_token,
                    google_access_token=tokens.get("access_token"),
                    token_expires_at=expires_at,
                    scopes=tokens.get("scope"),
                    status="connected",
                )
            )
        await self.db.flush()
        logger.info('email.connected org=%s', org_id)
        return "connected"


class EmailWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def get_account(self) -> EmailAccountView | None:
        acct = await canonical_org_account(self.db, self.scope.organization_id)
        if not acct:
            return None
        return _account_view(acct, org_email_from_name(self.scope.organization))

    async def list_accounts(self) -> list[EmailAccountView]:
        rows = (
            (
                await self.db.execute(
                    select(EmailAccount)
                    .where(EmailAccount.org_id == self.scope.organization_id)
                    .order_by(EmailAccount.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        from_name = org_email_from_name(self.scope.organization)
        return [
            _account_view(acct, from_name) for acct in rows if "gmail.send" in (acct.scopes or "")
        ]

    async def disconnect_account(self) -> bool:
        acct = await canonical_org_account(self.db, self.scope.organization_id)
        if not acct:
            return False
        await self.db.delete(acct)
        await self.db.flush()
        return True

    async def set_from_name(self, from_name: str | None) -> str | None:
        blob = dict(self.scope.organization.settings or {})
        email_cfg = dict(blob.get("email") or {})
        name = (from_name or "").strip()
        if name:
            email_cfg["from_name"] = name
        else:
            email_cfg.pop("from_name", None)
        blob["email"] = email_cfg
        self.scope.organization.settings = blob
        await self.db.flush()
        return org_email_from_name(self.scope.organization)

    async def send(
        self, *, to: str, subject: str, body: str, conversation_id: str | None = None
    ) -> SendResult:
        subject = (subject or "").strip()
        body = body or ""
        if not body.strip():
            raise BadRequest("email body required")
        acct = await canonical_org_account(
            self.db, self.scope.organization_id, require_scope="gmail.send"
        )
        if not acct:
            raise Conflict("no email account connected - connect one first")
        access_token = await fresh_access_token(self.db, acct)
        in_reply_to: str | None = None
        thread_id: str | None = None
        conv_uuid = None
        if conversation_id:
            try:
                conv_uuid = uuid.UUID(conversation_id)
            except ValueError:
                conv_uuid = None
        if conv_uuid:
            last_inbound = (
                await self.db.execute(
                    select(Activity)
                    .where(
                        Activity.org_id == self.scope.organization_id,
                        Activity.conversation_id == conv_uuid,
                        Activity.kind == "email",
                        Activity.direction == "inbound",
                    )
                    .order_by(Activity.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if last_inbound and last_inbound.meta:
                in_reply_to = last_inbound.meta.get("message_id_header")
                thread_id = last_inbound.meta.get("thread_id")
                if not subject:
                    prev = (last_inbound.meta.get("subject") or "").strip()
                    if prev:
                        subject = prev if prev.lower().startswith("re:") else f"Re: {prev}"
        result = await google_mail.send_email(
            from_email=acct.email,
            access_token=access_token,
            to=to,
            subject=subject,
            body_text=body,
            in_reply_to=in_reply_to,
            thread_id=thread_id,
            from_name=org_email_from_name(self.scope.organization),
        )
        logger.info('email.send org=%s status=%s mid=%s', self.scope.organization_id, result.get('status', 'failed'), result.get('message_id'))
        await _thread_outbound_email(
            self.db,
            org_id=self.scope.organization_id,
            from_email=acct.email,
            to=to,
            subject=subject,
            body=body,
            status=result.get("status", "failed"),
            message_id=result.get("message_id"),
        )
        return SendResult(
            status=result.get("status", "failed"), message_id=result.get("message_id")
        )
