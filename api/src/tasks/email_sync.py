from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from src.core.crypto import reseal_legacy_mailbox_tokens
from src.core.database import get_async_session_factory
from src.core.models.crm import Contact, Conversation
from src.core.models.email_account import EmailAccount
from src.integrations import google_mail
from src.services.timeline import record
from src.worker import celery_app

logger = logging.getLogger(__name__)
BACKFILL_LIMIT = 25


def _is_numeric_cursor(value: str | None) -> bool:
    return bool(value) and value.isdigit()


async def _fresh_access_token(db, acct: EmailAccount) -> str | None:
    await reseal_legacy_mailbox_tokens(db, acct)
    now = datetime.now(timezone.utc)
    if (
        acct.google_access_token
        and acct.token_expires_at
        and (acct.token_expires_at > now + timedelta(minutes=2))
    ):
        return acct.google_access_token
    try:
        tok = await google_mail.refresh(acct.google_refresh_token)
    except Exception as exc:
        logger.warning('email_sync.refresh_failed acct=%s %s', acct.id, type(exc).__name__)
        return None
    acct.google_access_token = tok.get("access_token")
    expires_in = int(tok.get("expires_in") or 3600)
    acct.token_expires_at = now + timedelta(seconds=expires_in)
    await db.flush()
    return acct.google_access_token


async def _process_message(db, acct: EmailAccount, access_token: str, gmail_id: str) -> bool:
    from src.core.models.activity import Activity

    dupe = (
        await db.execute(select(Activity.id).where(Activity.provider_message_id == gmail_id))
    ).scalar_one_or_none()
    if dupe:
        return False
    msg = await google_mail.get_message(access_token, gmail_id)
    if not msg:
        return False
    labels = set(msg.get("label_ids") or [])
    if "SENT" in labels or "DRAFT" in labels:
        return False
    from_email = msg.get("from_email")
    if not from_email or from_email == acct.email.lower():
        return False
    contact = (
        await db.execute(
            select(Contact).where(Contact.org_id == acct.org_id, Contact.email == from_email)
        )
    ).scalar_one_or_none()
    if contact is None:
        logger.info('email_sync.skip_unknown_sender acct=%s', acct.id)
        return False
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.org_id == acct.org_id,
                Conversation.contact_id == contact.id,
                Conversation.channel == "email",
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(org_id=acct.org_id, contact_id=contact.id, channel="email")
        db.add(conv)
        await db.flush()
    subject = msg.get("subject") or ""
    body = (msg.get("body_text") or "").strip()
    await record(
        db,
        org_id=acct.org_id,
        contact_id=contact.id,
        kind="email",
        direction="inbound",
        body=body,
        actor="contact",
        conversation_id=conv.id,
        provider_message_id=gmail_id,
        meta={
            "status": "received",
            "subject": subject,
            "from_email": from_email,
            "to_email": acct.email,
            "thread_id": msg.get("thread_id"),
            "message_id_header": msg.get("message_id_header"),
        },
    )
    preview = (f"{subject} - {body}" if subject else body)[:280]
    conv.last_message_at = datetime.now(timezone.utc)
    conv.last_message_preview = preview
    conv.unread_count = (conv.unread_count or 0) + 1
    await db.flush()
    logger.info('email_sync.inbound acct=%s contact=%s', acct.id, contact.id)
    return True


async def _poll_inbound_async() -> dict:
    factory = get_async_session_factory(system="email_sync")
    accounts_seen = ingested = 0
    async with factory() as db:
        accounts = (
            (await db.execute(select(EmailAccount).where(EmailAccount.status == "connected")))
            .scalars()
            .all()
        )
        for acct in accounts:
            accounts_seen += 1
            access_token = await _fresh_access_token(db, acct)
            if not access_token:
                continue
            try:
                if not _is_numeric_cursor(acct.last_history_id):
                    profile = await google_mail.get_profile(access_token)
                    acct.last_history_id = str(profile.get("historyId") or "")
                    await db.flush()
                    backfill_ids = await google_mail.list_recent_inbox_message_ids(
                        access_token, BACKFILL_LIMIT
                    )
                    for gmail_id in backfill_ids:
                        try:
                            if await _process_message(db, acct, access_token, gmail_id):
                                ingested += 1
                        except Exception as exc:
                            logger.warning(
                                "email_sync.backfill_failed id=%s %s", gmail_id, type(exc).__name__
                            )
                    await db.flush()
                    logger.info('email_sync.seeded acct=%s history_id=%s backfilled=%d', acct.id, acct.last_history_id, len(backfill_ids))
                    continue
                ids, latest = await google_mail.list_new_inbox_message_ids(
                    access_token, acct.last_history_id
                )
                if latest is None:
                    profile = await google_mail.get_profile(access_token)
                    acct.last_history_id = str(profile.get("historyId") or "")
                    await db.flush()
                    continue
                for gmail_id in ids:
                    try:
                        if await _process_message(db, acct, access_token, gmail_id):
                            ingested += 1
                    except Exception as exc:
                        logger.warning(
                            "email_sync.message_failed id=%s %s", gmail_id, type(exc).__name__
                        )
                acct.last_history_id = str(latest)
                await db.flush()
            except Exception as exc:
                logger.warning('email_sync.account_failed acct=%s %s', acct.id, type(exc).__name__)
        await db.commit()
    logger.info("email_sync.poll_cycle accounts=%d ingested=%d", accounts_seen, ingested)
    return {"accounts": accounts_seen, "ingested": ingested}


@celery_app.task(name="email.poll_inbound")
def poll_inbound_task() -> dict:
    return asyncio.run(_poll_inbound_async())
