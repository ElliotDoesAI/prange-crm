from __future__ import annotations
import json
import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db_context
from src.core.models.ads import SocialAccount, SocialPost
from src.services.ads import postiz as postiz_mod

logger = logging.getLogger(__name__)
UTC = timezone.utc
PUBLISH_CLAIM_TTL = timedelta(minutes=15)
_DUE_SQL = text(
    "SELECT id, org_id FROM crm.social_posts WHERE (status = 'scheduled' AND scheduled_at <= :now ::timestamptz) OR (status = 'publishing' AND claimed_at < now() - :ttl ::interval)"
)
_CLAIM_SQL = text(
    "UPDATE crm.social_posts SET status = 'publishing', claimed_at = now() WHERE id = :id ::uuid AND org_id = :org ::uuid AND (status = 'scheduled' OR (status = 'publishing' AND claimed_at < now() - :ttl ::interval)) RETURNING id, claimed_at"
)
_OUTCOME_SQL = text(
    "UPDATE crm.social_posts SET status = :status, error = :error, provider_refs = CAST(:refs AS jsonb), updated_at = now() WHERE id = :id ::uuid AND org_id = :org ::uuid AND status = 'publishing' AND claimed_at = :claimed ::timestamptz"
)
DEFAULT_FOREIGN_CLAIM_READER = get_db_context


def _is_unique_violation(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None) or exc
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == "23505"


class _MemorySavepoint:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _ensure_nested_savepoint(db: AsyncSession) -> None:
    if getattr(db, "begin_nested", None) is not None:
        return
    db.begin_nested = lambda: _MemorySavepoint()


def _open_claim_reader(reader):
    if reader is get_db_context:
        return get_db_context(system="ads.foreign_claim")
    return reader()


async def find_foreign_claims(
    integration_ids: Iterable[str],
    *,
    exclude_org_id: uuid.UUID,
    reader=DEFAULT_FOREIGN_CLAIM_READER,
) -> dict[str, str]:
    ids = [str(item).strip() for item in integration_ids if str(item).strip()]
    if not ids:
        return {}
    statement = select(SocialAccount.integration_id, SocialAccount.org_id).where(
        SocialAccount.integration_id.in_(ids),
        SocialAccount.active.is_(True),
        SocialAccount.org_id != exclude_org_id,
    )
    async with _open_claim_reader(reader) as session:
        rows = (await session.execute(statement)).all()
    claimed: dict[str, str] = {}
    for integration_id, owner_id in rows:
        claimed[str(integration_id)] = str(owner_id)
    return claimed


def _non_ownership_fields(integ: dict[str, Any]) -> tuple[str, Any, Any, dict[str, Any]]:
    platform = postiz_mod.normalize_platform(
        integ.get("providerIdentifier") or integ.get("provider")
    )
    name = integ.get("name") or integ.get("username")
    avatar = integ.get("picture") or integ.get("profilePicture")
    meta = {"provider_identifier": integ.get("providerIdentifier")}
    return (platform, name, avatar, meta)


class ChannelOwnershipError(Exception):
    def __init__(self, integration_ids: list[str], reason: str) -> None:
        self.integration_ids = list(integration_ids)
        self.reason = reason
        super().__init__(f"{reason}: {', '.join(self.integration_ids)}")


@dataclass(frozen=True, slots=True)
class OwnedAccounts:
    ids: set[str]
    by_platform: dict[str, str]
    platform_of: dict[str, str]


async def owned_integrations(db: AsyncSession, org_id: uuid.UUID) -> OwnedAccounts:
    rows = (
        (
            await db.execute(
                select(SocialAccount).where(
                    SocialAccount.org_id == org_id, SocialAccount.active.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    ids: set[str] = set()
    by_platform: dict[str, str] = {}
    platform_of: dict[str, str] = {}
    for row in rows:
        ids.add(row.integration_id)
        by_platform[row.platform] = row.integration_id
        platform_of[row.integration_id] = row.platform
    return OwnedAccounts(ids=ids, by_platform=by_platform, platform_of=platform_of)


def _truthy_integration_id(channel: Any) -> str | None:
    if not isinstance(channel, dict):
        return None
    raw = channel.get("integration_id")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw.strip()


async def validate_channels(
    db: AsyncSession, org_id: uuid.UUID, channels: list[dict]
) -> list[dict]:
    if not channels:
        return []
    owned = await owned_integrations(db, org_id)
    validated: list[dict] = []
    for channel in channels:
        integration_id = _truthy_integration_id(channel)
        if integration_id is None:
            raw = channel.get("integration_id") if isinstance(channel, dict) else None
            shown = "" if raw is None else str(raw)
            raise ChannelOwnershipError([shown], "missing_id")
        if integration_id not in owned.ids:
            own_row = (
                await db.execute(
                    select(SocialAccount).where(
                        SocialAccount.org_id == org_id,
                        SocialAccount.integration_id == integration_id,
                    )
                )
            ).scalar_one_or_none()
            reason = "inactive" if own_row is not None and (not own_row.active) else "unknown"
            raise ChannelOwnershipError([integration_id], reason)
        rewritten = dict(channel)
        rewritten["integration_id"] = integration_id
        rewritten["platform"] = owned.platform_of[integration_id]
        validated.append(rewritten)
    return validated


async def sync_social_accounts(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    client: postiz_mod.PostizClient | None = None,
    reader=DEFAULT_FOREIGN_CLAIM_READER,
) -> tuple[list[SocialAccount], list[str]]:
    poster = client or postiz_mod.PostizClient()
    integrations = await poster.list_integrations()
    existing = {
        a.integration_id: a
        for a in (await db.execute(select(SocialAccount).where(SocialAccount.org_id == org_id)))
        .scalars()
        .all()
    }
    postiz_ids: list[str] = []
    for integ in integrations:
        integration_id = str(integ.get("id") or "").strip()
        if integration_id:
            postiz_ids.append(integration_id)
    foreign = await find_foreign_claims(postiz_ids, exclude_org_id=org_id, reader=reader)
    seen: set[str] = set()
    refused: list[str] = []
    _ensure_nested_savepoint(db)
    for integ in integrations:
        integration_id = str(integ.get("id") or "").strip()
        if not integration_id:
            continue
        seen.add(integration_id)
        platform, name, avatar, meta = _non_ownership_fields(integ)
        disabled = bool(integ.get("disabled"))
        row = existing.get(integration_id)
        if integration_id in foreign:
            if row is not None and row.active:
                row.platform = platform
                row.name = name
                row.avatar_url = avatar
                row.meta = meta
            else:
                refused.append(integration_id)
            continue
        created = None
        try:
            async with db.begin_nested():
                if row is None:
                    created = SocialAccount(org_id=org_id, integration_id=integration_id)
                    db.add(created)
                    row = created
                row.platform = platform
                row.name = name
                row.avatar_url = avatar
                row.active = not disabled
                row.meta = meta
                await db.flush()
            if created is not None:
                existing[integration_id] = created
        except IntegrityError as exc:
            if not _is_unique_violation(exc):
                raise
            refused.append(integration_id)
            if created is not None and created in db:
                db.expunge(created)
            logger.info(
                "social sync org=%s refused unique active claim %s (sqlstate=23505)",
                org_id,
                integration_id,
            )
            continue
    for integration_id, row in existing.items():
        if integration_id not in seen and row.active:
            row.active = False
    await db.flush()
    rows = (
        (
            await db.execute(
                select(SocialAccount)
                .where(SocialAccount.org_id == org_id)
                .order_by(SocialAccount.active.desc(), SocialAccount.platform)
            )
        )
        .scalars()
        .all()
    )
    if refused:
        logger.info("social sync org=%s refused foreign claims: %s", org_id, ",".join(refused))
    return (list(rows), refused)


async def _write_publish_outcome(
    db: AsyncSession,
    *,
    post_id: uuid.UUID,
    org_id: uuid.UUID,
    claimed_at: datetime,
    status: str,
    error: str | None,
    refs: dict[str, Any] | None,
) -> int:
    result = await db.execute(
        _OUTCOME_SQL,
        {
            "status": status,
            "error": error,
            "refs": json.dumps(refs) if refs is not None else None,
            "id": str(post_id),
            "org": str(org_id),
            "claimed": claimed_at,
        },
    )
    return int(result.rowcount or 0)


async def publish_due_posts(
    db: AsyncSession, *, now: datetime | None = None, client: postiz_mod.PostizClient | None = None
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    due = (await db.execute(_DUE_SQL, {"now": now, "ttl": PUBLISH_CLAIM_TTL})).all()
    posted = failed = skipped = 0
    if not due:
        return {"posted": 0, "failed": 0, "skipped": 0}
    if client is None and (not postiz_mod.is_configured()):
        logger.info("Postiz not configured - %d due post(s) left scheduled", len(due))
        return {"posted": 0, "failed": 0, "skipped": len(due)}
    poster = client or postiz_mod.PostizClient()
    account_cache: dict[uuid.UUID, OwnedAccounts] = {}

    async def _owned(org_id: uuid.UUID) -> OwnedAccounts:
        if org_id not in account_cache:
            account_cache[org_id] = await owned_integrations(db, org_id)
        return account_cache[org_id]

    for row in due:
        claimed = (
            await db.execute(
                _CLAIM_SQL, {"id": str(row.id), "org": str(row.org_id), "ttl": PUBLISH_CLAIM_TTL}
            )
        ).first()
        if claimed is None:
            continue
        await db.commit()
        claim_token = claimed.claimed_at
        post = (
            await db.execute(
                select(SocialPost).where(SocialPost.id == row.id, SocialPost.org_id == row.org_id)
            )
        ).scalar_one()
        channels = post.channels or []
        if not channels:
            wrote = await _write_publish_outcome(
                db,
                post_id=post.id,
                org_id=post.org_id,
                claimed_at=claim_token,
                status="failed",
                error="no channels configured",
                refs=None,
            )
            await db.commit()
            if wrote:
                skipped += 1
            continue
        owned = await _owned(post.org_id)
        resolved: list[dict] = []
        missing: list[str] = []
        for ch in channels:
            integration_id = ch.get("integration_id") or owned.by_platform.get(
                ch.get("platform", "")
            )
            if not integration_id:
                missing.append(ch.get("platform") or "unknown")
                continue
            resolved.append({"integration_id": integration_id, "platform": ch.get("platform", "")})
        if missing:
            wrote = await _write_publish_outcome(
                db,
                post_id=post.id,
                org_id=post.org_id,
                claimed_at=claim_token,
                status="failed",
                error="no connected account for: "
                + ", ".join(sorted(set(missing)))
                + " - connect it in Social → Accounts",
                refs=None,
            )
            await db.commit()
            if wrote:
                failed += 1
            continue
        unowned = sorted(
            {item["integration_id"] for item in resolved if item["integration_id"] not in owned.ids}
        )
        if unowned:
            wrote = await _write_publish_outcome(
                db,
                post_id=post.id,
                org_id=post.org_id,
                claimed_at=claim_token,
                status="failed",
                error="integration is not an active account of this organization: "
                + ", ".join(unowned),
                refs=None,
            )
            await db.commit()
            if wrote:
                failed += 1
            continue
        try:
            result = await poster.create_post(
                content=post.body, channels=resolved, schedule_date=None, media_ids=None
            )
        except Exception as exc:
            wrote = await _write_publish_outcome(
                db,
                post_id=post.id,
                org_id=post.org_id,
                claimed_at=claim_token,
                status="failed",
                error=str(exc)[:1000],
                refs=None,
            )
            await db.commit()
            if wrote:
                failed += 1
            logger.warning("social post %s failed: %s", post.id, exc)
            continue
        wrote = await _write_publish_outcome(
            db,
            post_id=post.id,
            org_id=post.org_id,
            claimed_at=claim_token,
            status="posted",
            error=None,
            refs={"postiz": result},
        )
        await db.commit()
        if wrote:
            posted += 1
    return {"posted": posted, "failed": failed, "skipped": skipped}
