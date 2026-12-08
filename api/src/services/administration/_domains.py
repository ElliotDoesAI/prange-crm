from __future__ import annotations
import logging
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.dependencies import CurrentUser
from src.core.models.organization import Organization, OrgMember
from src.core.permissions import audit
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.branding import _normalize_custom_domain
from src.services.dns_verification import (
    AiodnsResolver,
    DnsResolver,
    ResolverError,
    txt_matches,
    verification_txt_value,
)
from src.services.timeline import actor_for_user, record as timeline_record

logger = logging.getLogger(__name__)
_OPERATOR_ROLES = {"owner", "admin"}
_RELEASE_PATH = "DELETE /orgs/{org_id}/domain"


def _is_unique_violation(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None) or exc
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == "23505"


def _snapshot(org: Organization) -> dict[str, Any]:
    host = org.custom_domain
    token = org.domain_token
    record = None
    if host and token:
        record = {
            "type": "TXT",
            "name": f"_crm-verify.{host}",
            "value": verification_txt_value(token),
        }
    verified_at = org.domain_verified_at
    return {
        "host": host,
        "status": org.domain_status,
        "token": token if org.domain_status == "unverified" else token,
        "record": record,
        "verified_at": verified_at.isoformat() if verified_at is not None else None,
    }


async def rebackfill_jsonb_host(db: AsyncSession, org_id: uuid.UUID) -> None:
    await db.execute(
        text(
            "\n            UPDATE crm.organizations\n            SET custom_domain = lower(trim(settings->'branding'->>'custom_domain')),\n                domain_status = 'unverified'\n            WHERE id = :id\n              AND custom_domain IS NULL\n              AND domain_status IS NULL\n              AND nullif(trim(settings->'branding'->>'custom_domain'), '') IS NOT NULL\n            "
        ),
        {"id": org_id},
    )


class DomainWorkflows:
    def __init__(
        self, db: AsyncSession, user: CurrentUser, resolver: DnsResolver | None = None
    ) -> None:
        self.db = db
        self.user = user
        self.resolver = resolver or AiodnsResolver()

    async def _membership(self, org_id: uuid.UUID) -> OrgMember:
        membership = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == org_id, OrgMember.user_id == self.user.user_id
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            raise NotFound("org not found")
        return membership

    async def _load_live_org(self, org_id: uuid.UUID) -> Organization:
        member = await self._membership(org_id)
        if member.role not in _OPERATOR_ROLES or member.is_client:
            raise Forbidden("only the managing operator can configure the client window")
        org_row = (
            await self.db.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        if org_row is None:
            raise NotFound("org not found")
        if org_row.deactivated_at is not None:
            raise Forbidden("org_deactivated")
        return org_row

    async def claim(self, org_id: uuid.UUID, host: str) -> dict[str, Any]:
        await rebackfill_jsonb_host(self.db, org_id)
        org_row = await self._load_live_org(org_id)
        normalized = _normalize_custom_domain(host)
        if not normalized:
            raise InvalidInput("host is required")
        current = _normalize_custom_domain(org_row.custom_domain or "")
        if org_row.domain_status == "verified" and current == normalized:
            return _snapshot(org_row)
        if org_row.domain_status == "verified" and current != normalized:
            raise Conflict(f"domain already verified; {_RELEASE_PATH} to release")
        token = secrets.token_urlsafe(32)
        try:
            async with self.db.begin_nested():
                org_row.custom_domain = normalized
                org_row.domain_status = "unverified"
                org_row.domain_token = token
                org_row.domain_verified_at = None
                org_row.domain_verified_by = None
                await self.db.flush()
        except IntegrityError as exc:
            if _is_unique_violation(exc):
                raise Conflict("domain_claimed_elsewhere") from exc
            raise
        await timeline_record(
            self.db,
            org_id=org_id,
            contact_id=None,
            kind="domain_claimed",
            body=f"claimed {normalized}",
            actor=actor_for_user(self.user.user_id),
            meta={"host": normalized},
        )
        logger.info("orgs.domain_claimed org=%s host=%s", org_id, normalized)
        return _snapshot(org_row)

    async def verify(
        self, org_id: uuid.UUID, *, resolver: DnsResolver | None = None
    ) -> dict[str, Any]:
        org_row = await self._load_live_org(org_id)
        host = org_row.custom_domain
        token = org_row.domain_token
        if not host or not token or org_row.domain_status == "removed":
            raise InvalidInput("no pending domain claim")
        lookup = resolver or self.resolver
        name = f"_crm-verify.{host}"
        try:
            records = await lookup.txt(name)
        except ResolverError as exc:
            raise InvalidInput(
                {"message": "domain verification failed", "reason": "resolver_error"}
            ) from exc
        except Exception as exc:
            raise InvalidInput(
                {"message": "domain verification failed", "reason": "resolver_error"}
            ) from exc
        if not records:
            raise InvalidInput(
                {"message": "domain verification failed", "reason": "txt_record_not_found"}
            )
        if not txt_matches(records, token):
            raise InvalidInput(
                {"message": "domain verification failed", "reason": "token_mismatch"}
            )
        try:
            async with self.db.begin_nested():
                org_row.domain_status = "verified"
                org_row.domain_verified_at = datetime.now(UTC)
                org_row.domain_verified_by = self.user.user_id
                await self.db.flush()
        except IntegrityError as exc:
            if _is_unique_violation(exc):
                raise Conflict("domain_claimed_elsewhere") from exc
            raise
        await timeline_record(
            self.db,
            org_id=org_id,
            contact_id=None,
            kind="domain_verified",
            body=f"verified {host}",
            actor=actor_for_user(self.user.user_id),
            meta={"host": host},
        )
        await audit(
            self.db,
            org_id=org_id,
            actor_user_id=self.user.user_id,
            action="domain_verified",
            target_type="organization",
            target_id=str(org_id),
            meta={"host": host},
        )
        logger.info("orgs.domain_verified org=%s host=%s", org_id, host)
        snap = _snapshot(org_row)
        return {"status": "verified", "verified_at": snap["verified_at"]}

    async def remove(self, org_id: uuid.UUID) -> dict[str, Any]:
        org_row = await self._load_live_org(org_id)
        host = org_row.custom_domain
        if not host:
            raise InvalidInput("no custom domain to remove")
        org_row.domain_status = "removed"
        org_row.domain_token = None
        org_row.domain_verified_at = None
        org_row.domain_verified_by = None
        await self.db.flush()
        await timeline_record(
            self.db,
            org_id=org_id,
            contact_id=None,
            kind="domain_removed",
            body=f"removed {host}",
            actor=actor_for_user(self.user.user_id),
            meta={"host": host},
        )
        logger.info("orgs.domain_removed org=%s host=%s", org_id, host)
        return {"status": "removed", "host": host}
