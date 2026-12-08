from __future__ import annotations
from html import escape
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.dependencies import CurrentUser
from src.core.models.crm import Tenant
from src.core.models.organization import Organization, OrgMember
from src.core.permissions import audit
from src.core.scope import Scope
from src.core.scoping import is_reseller, org_in_scope
from src.core.tenancy import AGENCY_ORG_ID
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.branding import effective_branding, effective_logo_url
from src.services.provision import provision_org
from src.services.timezone import org_timezone

logger = logging.getLogger(__name__)
_CREATE_ROLES = {"owner", "admin"}
_DEFAULT_CLIENT_NAV = ["/dashboard/inbox"]
_ORG_DELETE_EXPLICIT_TABLES = ("outcome_tracking_audit",)


def slugify(name: str) -> str:
    slug = name.lower().strip()
    slug = re.sub("[^a-z0-9\\s-]", "", slug)
    slug = re.sub("[\\s-]+", "-", slug)
    return slug.strip("-") or "org"


def org_summary(
    org: Organization,
    *,
    role: str,
    is_client: bool = False,
    assigned_data_only: bool = False,
    effective_logo: str | None = None,
    branding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "role": role,
        "parent_org_id": org.parent_org_id,
        "org_type": org.org_type,
        "is_agency": is_reseller(org),
        "is_client": is_client,
        "assigned_data_only": assigned_data_only,
        "timezone": org_timezone(org),
        "effective_logo_url": effective_logo,
        "effective_branding": branding,
        "deactivated_at": getattr(org, "deactivated_at", None),
    }


def chat_embed_snippet(key: str | None) -> str:
    if not key:
        return ""
    base = (settings.app_base_url or "https://example.com").rstrip("/")
    return f'<script src="{escape(base)}/api/v1/public/chat/widget.js" data-crm-chat-key="{escape(key)}" async></script>'


class OrgWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list_clients(self) -> list[dict[str, Any]]:
        if not is_reseller(self.scope.organization):
            return []
        result = await self.db.execute(
            select(Organization)
            .where(Organization.parent_org_id == self.scope.organization_id)
            .order_by(Organization.created_at)
        )
        children = result.scalars().all()
        return [
            org_summary(child, role=self.scope.viewer.role)
            for child in children
            if org_in_scope(self.scope.organization, child)
        ]

    async def create(self, name: str) -> dict[str, Any]:
        if self.scope.viewer.role not in _CREATE_ROLES:
            raise Forbidden("only owners/admins can create subaccounts")
        slug = slugify(name) + "-" + uuid.uuid4().hex[:6]
        new_org = Organization(name=name, slug=slug, parent_org_id=self.scope.organization_id)
        self.db.add(new_org)
        await self.db.flush()
        member = OrgMember(org_id=new_org.id, user_id=self.scope.user_id, role="owner")
        self.db.add(member)
        await self.db.flush()
        tenant = await provision_org(self.db, org_id=new_org.id)
        logger.info(
            "orgs.subaccount_created org=%s parent=%s slug=%s by_user=%s loc=%s",
            new_org.id,
            self.scope.organization_id,
            slug,
            self.scope.user_id,
            tenant.location_id,
        )
        return {
            "id": new_org.id,
            "name": new_org.name,
            "slug": new_org.slug,
            "parent_org_id": new_org.parent_org_id,
            "location_id": tenant.location_id,
        }


class OrgDirectory:
    def __init__(self, db: AsyncSession, user: CurrentUser) -> None:
        self.db = db
        self.user = user

    async def list_memberships(self) -> list[dict[str, Any]]:
        result = await self.db.execute(
            select(OrgMember, Organization)
            .join(Organization, Organization.id == OrgMember.org_id)
            .where(OrgMember.user_id == self.user.user_id, Organization.deactivated_at.is_(None))
        )
        rows = result.all()
        out: list[dict[str, Any]] = []
        for member, org in rows:
            out.append(
                org_summary(
                    org,
                    role=member.role,
                    is_client=member.is_client,
                    assigned_data_only=member.assigned_data_only,
                    effective_logo=await effective_logo_url(self.db, org),
                    branding=await effective_branding(self.db, org),
                )
            )
        return out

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

    async def _operator_membership(self, org_id: uuid.UUID) -> OrgMember:
        member = await self._membership(org_id)
        if member.role not in _CREATE_ROLES or member.is_client:
            raise Forbidden("only the managing operator can configure the client window")
        return member

    async def _load_org(self, org_id: uuid.UUID) -> Organization:
        org_row = (
            await self.db.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        if org_row is None:
            raise NotFound("org not found")
        return org_row

    async def rename(self, org_id: uuid.UUID, name: str) -> dict[str, Any]:
        membership = await self._membership(org_id)
        if membership.role not in _CREATE_ROLES:
            raise Forbidden("only owners/admins can rename a subaccount")
        org_row = await self._load_org(org_id)
        org_row.name = name.strip()
        await self.db.flush()
        logger.info(
            "orgs.renamed org=%s new_name=%s by_user=%s", org_id, org_row.name, self.user.user_id
        )
        return org_summary(
            org_row,
            role=membership.role,
            is_client=bool(getattr(membership, "is_client", False)),
            assigned_data_only=bool(getattr(membership, "assigned_data_only", False)),
        )

    async def _refuse_billing_attachment(self, org_id: uuid.UUID) -> None:
        from src.core.models.billing import Wallet

        wallet = (
            await self.db.execute(select(Wallet).where(Wallet.org_id == org_id))
        ).scalar_one_or_none()
        if wallet is not None and int(wallet.balance_cents) != 0:
            raise Conflict(
                {
                    "message": "org_has_billing_attachment",
                    "attachment": {"kind": "wallet", "balance_cents": int(wallet.balance_cents)},
                }
            )
        inv = (
            await self.db.execute(
                text(
                    "SELECT id::text, status FROM crm.client_invoices WHERE org_id = :oid AND status IN ('draft','sent') LIMIT 1"
                ),
                {"oid": org_id},
            )
        ).first()
        if inv is not None:
            raise Conflict(
                {
                    "message": "org_has_billing_attachment",
                    "attachment": {"kind": "client_invoice", "id": inv[0], "status": inv[1]},
                }
            )

    async def delete(self, org_id: uuid.UUID, confirm_name: str) -> dict[str, Any]:
        membership = await self._membership(org_id)
        if membership.role != "owner" or getattr(membership, "is_client", False):
            raise Forbidden("only a non-client owner can delete a subaccount")
        if org_id == AGENCY_ORG_ID:
            raise Forbidden("the managing workspace cannot be deleted")
        org_row = await self._load_org(org_id)
        if is_reseller(org_row):
            raise Forbidden("a managing workspace cannot be deleted")
        if confirm_name != org_row.name:
            raise InvalidInput("confirm_name does not match the subaccount name")
        live_child = (
            await self.db.execute(
                select(Organization.id)
                .where(Organization.parent_org_id == org_id, Organization.deactivated_at.is_(None))
                .limit(1)
            )
        ).first()
        if live_child is not None:
            raise Conflict("delete this org's child subaccounts first")
        await self._refuse_billing_attachment(org_id)
        org_row.deactivated_at = datetime.now(timezone.utc)
        org_row.deactivated_by = self.user.user_id
        org_row.deactivation_reason = "operator_deactivated"
        audit_org_id = org_row.parent_org_id or AGENCY_ORG_ID
        await audit(
            self.db,
            org_id=audit_org_id,
            actor_user_id=self.user.user_id,
            action="org_deactivated",
            target_type="organization",
            target_id=str(org_id),
            meta={"name": org_row.name, "slug": org_row.slug},
        )
        from src.services.timeline import actor_for_user, record as record_activity

        await record_activity(
            self.db,
            org_id=audit_org_id,
            contact_id=None,
            kind="org_deactivated",
            body=f"Deactivated {org_row.name}",
            actor=actor_for_user(self.user.user_id),
            meta={"name": org_row.name, "slug": org_row.slug, "org_id": str(org_id)},
        )
        await self.db.flush()
        logger.info(
            "orgs.deactivated org=%s slug=%s by_user=%s", org_id, org_row.slug, self.user.user_id
        )
        return {"deleted": True, "id": str(org_id), "name": org_row.name, "deactivated": True}

    async def restore(self, org_id: uuid.UUID) -> dict[str, Any]:
        membership = await self._membership(org_id)
        if membership.role != "owner" or getattr(membership, "is_client", False):
            raise Forbidden("only a non-client owner can restore a subaccount")
        if org_id == AGENCY_ORG_ID:
            raise Forbidden("the managing workspace cannot be restored")
        org_row = await self._load_org(org_id)
        if is_reseller(org_row):
            raise Forbidden("a managing workspace cannot be restored")
        if org_row.parent_org_id is not None:
            parent = await self._load_org(org_row.parent_org_id)
            if getattr(parent, "deactivated_at", None) is not None:
                raise Forbidden("parent_org_deactivated")
        if getattr(org_row, "deactivated_at", None) is None:
            return org_summary(
                org_row,
                role=membership.role,
                is_client=bool(getattr(membership, "is_client", False)),
                assigned_data_only=bool(getattr(membership, "assigned_data_only", False)),
            )
        org_row.deactivated_at = None
        org_row.deactivated_by = None
        org_row.deactivation_reason = None
        audit_org_id = org_row.parent_org_id or AGENCY_ORG_ID
        await audit(
            self.db,
            org_id=audit_org_id,
            actor_user_id=self.user.user_id,
            action="org_restored",
            target_type="organization",
            target_id=str(org_id),
            meta={"name": org_row.name, "slug": org_row.slug},
        )
        from src.services.timeline import actor_for_user, record as record_activity

        await record_activity(
            self.db,
            org_id=audit_org_id,
            contact_id=None,
            kind="org_restored",
            body=f"Restored {org_row.name}",
            actor=actor_for_user(self.user.user_id),
            meta={"name": org_row.name, "slug": org_row.slug, "org_id": str(org_id)},
        )
        await self.db.flush()
        logger.info(
            "orgs.restored org=%s slug=%s by_user=%s", org_id, org_row.slug, self.user.user_id
        )
        return org_summary(
            org_row,
            role=membership.role,
            is_client=bool(getattr(membership, "is_client", False)),
            assigned_data_only=bool(getattr(membership, "assigned_data_only", False)),
        )

    async def purge(self, org_id: uuid.UUID, confirm_name: str) -> dict[str, Any]:
        membership = await self._membership(org_id)
        if membership.role != "owner" or getattr(membership, "is_client", False):
            raise Forbidden("only a non-client owner can purge a subaccount")
        if org_id == AGENCY_ORG_ID:
            raise Forbidden("the managing workspace cannot be deleted")
        org_row = await self._load_org(org_id)
        if is_reseller(org_row):
            raise Forbidden("a managing workspace cannot be deleted")
        if confirm_name != org_row.name:
            raise InvalidInput("confirm_name does not match the subaccount name")
        if getattr(org_row, "deactivated_at", None) is None:
            raise Conflict("org_not_deactivated")
        cutoff = datetime.now(timezone.utc) - timedelta(days=int(settings.org_purge_grace_days))
        if org_row.deactivated_at >= cutoff:
            raise Conflict("org_purge_grace_active")
        for tbl in _ORG_DELETE_EXPLICIT_TABLES:
            await self.db.execute(
                text(f"DELETE FROM crm.{tbl} WHERE org_id = :oid"), {"oid": str(org_id)}
            )
        audit_org_id = org_row.parent_org_id or AGENCY_ORG_ID
        await audit(
            self.db,
            org_id=audit_org_id,
            actor_user_id=self.user.user_id,
            action="org_deleted",
            target_type="organization",
            target_id=str(org_id),
            meta={"name": org_row.name, "slug": org_row.slug},
        )
        name = org_row.name
        slug = org_row.slug
        await self.db.delete(org_row)
        await self.db.flush()
        logger.info("orgs.purged org=%s slug=%s by_user=%s", org_id, slug, self.user.user_id)
        return {"deleted": True, "id": str(org_id), "name": name}

    async def tenant(self, org_id: uuid.UUID) -> dict[str, Any]:
        membership = (
            await self.db.execute(
                select(OrgMember.id).where(
                    OrgMember.org_id == org_id, OrgMember.user_id == self.user.user_id
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            raise Forbidden("not a member of this org")
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == org_id))
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFound("no tenant")
        return {
            "location_id": tenant.location_id,
            "primary_number": tenant.primary_number,
            "sms_number": tenant.sms_number,
        }

    async def set_timezone(self, org_id: uuid.UUID, timezone_name: str) -> dict[str, Any]:
        await self._operator_membership(org_id)
        tz = (timezone_name or "").strip()
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
            raise InvalidInput(f"unknown IANA timezone: {tz}") from exc
        org_row = await self._load_org(org_id)
        org_row.settings = {**(org_row.settings or {}), "timezone": tz}
        await self.db.flush()
        logger.info("orgs.timezone_set org=%s tz=%s by_user=%s", org_id, tz, self.user.user_id)
        return {"timezone": tz}

    async def get_client_window(self, org_id: uuid.UUID) -> dict[str, Any]:
        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        stored = (org_row.settings or {}).get("client_window")
        if stored and isinstance(stored.get("nav"), list):
            return {
                "nav": stored["nav"],
                "enabled": bool(stored.get("enabled", True)),
                "stored": True,
            }
        return {"nav": list(_DEFAULT_CLIENT_NAV), "enabled": False, "stored": False}

    async def put_client_window(
        self, org_id: uuid.UUID, *, nav: list[str], enabled: bool
    ) -> dict[str, Any]:
        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        clean = [
            href
            for href in dict.fromkeys(nav)
            if isinstance(href, str) and href.startswith("/dashboard")
        ]
        settings_obj = dict(org_row.settings or {})
        settings_obj["client_window"] = {"nav": clean, "enabled": enabled}
        org_row.settings = settings_obj
        await self.db.flush()
        logger.info(
            "orgs.client_window_updated org=%s nav=%d enabled=%s by_user=%s",
            org_id,
            len(clean),
            enabled,
            self.user.user_id,
        )
        return {"nav": clean, "enabled": enabled, "stored": True}

    async def get_chat_widget(self, org_id: uuid.UUID) -> dict[str, Any]:
        from src.services.chat_widget import merge_widget_cfg

        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        stored = (org_row.settings or {}).get("chat_widget") or {}
        cfg = merge_widget_cfg(stored)
        key = stored.get("widget_key")
        return {**cfg, "widget_key": key, "embed": chat_embed_snippet(key)}

    async def put_chat_widget(self, org_id: uuid.UUID, body: Any) -> dict[str, Any]:
        from src.services.chat_widget import gen_widget_key, merge_widget_cfg

        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        settings_obj = dict(org_row.settings or {})
        existing = dict(settings_obj.get("chat_widget") or {})
        key = existing.get("widget_key") or gen_widget_key()
        settings_obj["chat_widget"] = {
            "enabled": body.enabled,
            "business_name": body.business_name,
            "greeting": body.greeting,
            "ack": body.ack,
            "accent_color": body.accent_color,
            "require_phone": body.require_phone,
            "widget_key": key,
        }
        org_row.settings = settings_obj
        await self.db.flush()
        logger.info(
            "orgs.chat_widget_updated org=%s enabled=%s by_user=%s",
            org_id,
            body.enabled,
            self.user.user_id,
        )
        cfg = merge_widget_cfg(settings_obj["chat_widget"])
        return {**cfg, "widget_key": key, "embed": chat_embed_snippet(key)}

    async def get_rebilling(self, org_id: uuid.UUID) -> dict[str, Any]:
        from src.services import rebilling

        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        stored = (org_row.settings or {}).get("rebilling")
        policy = rebilling.normalize_policy(stored)
        return {**policy, "stored": stored is not None}

    async def put_rebilling(self, org_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        from src.services import rebilling

        await self._operator_membership(org_id)
        org_row = await self._load_org(org_id)
        policy = rebilling.normalize_policy(payload)
        settings_obj = dict(org_row.settings or {})
        settings_obj["rebilling"] = policy
        org_row.settings = settings_obj
        await self.db.flush()
        logger.info(
            "orgs.rebilling_updated org=%s enabled=%s mode=%s bps=%s flat=%s by_user=%s",
            org_id,
            policy["enabled"],
            policy["mode"],
            policy["percent_bps"],
            policy["flat_cents"],
            self.user.user_id,
        )
        return {**policy, "stored": True}

    async def get_branding(self, org_id: uuid.UUID) -> dict[str, Any]:
        from src.services.administration._domains import rebackfill_jsonb_host
        from src.services.branding import (
            branding_of,
            canonical_brand_asset,
            _normalize_custom_domain,
        )

        await self._operator_membership(org_id)
        await rebackfill_jsonb_host(self.db, org_id)
        org_row = await self._load_org(org_id)
        stored = branding_of(org_row)
        effective = await effective_branding(self.db, org_row)
        status = org_row.domain_status
        token = org_row.domain_token if status == "unverified" else None
        verified_at = org_row.domain_verified_at
        return {
            "product_name": stored.get("product_name"),
            "logo_url": canonical_brand_asset(stored["logo_url"])
            if stored.get("logo_url")
            else stored.get("logo_url"),
            "logo_url_light": canonical_brand_asset(stored["logo_url_light"])
            if stored.get("logo_url_light")
            else stored.get("logo_url_light"),
            "favicon_url": stored.get("favicon_url"),
            "accent_color": stored.get("accent_color"),
            "custom_domain": org_row.custom_domain
            or _normalize_custom_domain(stored.get("custom_domain") or "")
            or None,
            "domain_status": status,
            "domain_token": token,
            "domain_verified_at": verified_at.isoformat() if verified_at is not None else None,
            "stored": bool(stored),
            "effective": effective,
        }

    async def put_branding(self, org_id: uuid.UUID, body: Any) -> dict[str, Any]:
        from src.services.administration._domains import rebackfill_jsonb_host
        from src.services.branding import _normalize_custom_domain, branding_of, normalize_branding

        await self._operator_membership(org_id)
        await rebackfill_jsonb_host(self.db, org_id)
        org_row = await self._load_org(org_id)
        requested = None
        raw_host = getattr(body, "custom_domain", None)
        if isinstance(raw_host, str) and raw_host.strip():
            requested = _normalize_custom_domain(raw_host)
        column_host = _normalize_custom_domain(org_row.custom_domain or "") or None
        if requested is not None and requested != column_host:
            raise Conflict("custom_domain is claimed via POST /orgs/{org_id}/domain/claim")
        branding = normalize_branding(
            body.logo_url,
            None,
            product_name=body.product_name,
            logo_url_light=body.logo_url_light,
            favicon_url=body.favicon_url,
            accent_color=body.accent_color,
        )
        branding.pop("custom_domain", None)
        settings_obj = dict(org_row.settings or {})
        settings_obj["branding"] = branding
        org_row.settings = settings_obj
        await self.db.flush()
        effective = await effective_branding(self.db, org_row)
        stored = branding_of(org_row)
        status = org_row.domain_status
        token = org_row.domain_token if status == "unverified" else None
        verified_at = org_row.domain_verified_at
        logger.info(
            "orgs.branding_updated org=%s name=%s has_logo=%s accent=%s domain=%s by_user=%s",
            org_id,
            branding.get("product_name"),
            bool(branding.get("logo_url")),
            branding.get("accent_color"),
            org_row.custom_domain,
            self.user.user_id,
        )
        return {
            "product_name": branding.get("product_name"),
            "logo_url": branding.get("logo_url"),
            "logo_url_light": branding.get("logo_url_light"),
            "favicon_url": branding.get("favicon_url"),
            "accent_color": branding.get("accent_color"),
            "custom_domain": org_row.custom_domain,
            "domain_status": status,
            "domain_token": token,
            "domain_verified_at": verified_at.isoformat() if verified_at is not None else None,
            "stored": bool(stored),
            "effective": effective,
        }

    async def upload_branding(
        self, org_id: uuid.UUID, *, slot: str, data: bytes, content_type: str, filename: str | None
    ) -> dict[str, Any]:
        from src.integrations import storage

        await self._operator_membership(org_id)
        if slot not in storage.BRANDING_SLOTS:
            raise InvalidInput("slot must be one of: light, dark, mark")
        result = await storage.upload_branding_image(
            org_id=str(org_id), slot=slot, data=data, content_type=content_type, filename=filename
        )
        if not result.get("ok"):
            raise InvalidInput(result.get("error") or "upload failed")
        logger.info(
            "orgs.branding_asset_uploaded org=%s slot=%s path=%s by_user=%s",
            org_id,
            slot,
            result.get("path"),
            self.user.user_id,
        )
        return {"ok": True, "slot": slot, "url": result["url"], "path": result["path"]}

    async def provision_calendar(self, org_id: uuid.UUID, body: Any) -> dict[str, Any]:
        from src.services.calendar_onboard import TIERS, provision_booking_ready

        await self._operator_membership(org_id)
        tier = (body.tier or "").strip().lower()
        if tier not in TIERS:
            raise InvalidInput(f"tier must be one of {TIERS}")
        await self._load_org(org_id)
        try:
            result = await provision_booking_ready(
                self.db,
                org_id=org_id,
                tier=tier,
                staff_user_ids=body.staff_user_ids or None,
                business_hours=body.business_hours or None,
                timezone_name=body.timezone,
                estimate_visits_per_day=body.estimate_visits_per_day,
                event_label=body.event_label,
            )
        except ValueError as exc:
            raise InvalidInput(str(exc)) from exc
        logger.info(
            "orgs.calendar_provisioned org=%s tier=%s created=%s by_user=%s",
            org_id,
            tier,
            result.get("created"),
            self.user.user_id,
        )
        return result
