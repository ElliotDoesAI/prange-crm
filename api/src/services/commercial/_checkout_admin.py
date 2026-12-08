from __future__ import annotations
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select
from src.core.config import settings
from src.core.models.billing import BillingProfile
from src.core.models.checkout import Offer
from src.core.models.crm import Contact
from src.core.permissions import audit
from src.core.scope import Scope
from src.core.tenancy import AGENCY_ORG_ID
from src.services import checkout as checkout_svc
from src.services._errors import BadRequest, Forbidden, NotFound

UTC = timezone.utc


@dataclass(frozen=True, slots=True)
class LinkBundle:
    link: Any
    offer: Any
    contact: Contact | None = None


class CheckoutAdminWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _require_agency(self) -> None:
        if self.scope.organization_id != AGENCY_ORG_ID:
            raise Forbidden("Checkout links require a managing workspace.")

    async def payment_status(self) -> dict[str, Any]:
        profile = (
            await self.db.execute(
                select(BillingProfile).where(BillingProfile.org_id == self.scope.organization_id)
            )
        ).scalar_one_or_none()
        if profile is None:
            return {"recorded": False, "status": "none", "subscription_id": None}
        status = (profile.status or "none").strip() or "none"
        return {
            "recorded": True,
            "status": status,
            "subscription_id": profile.stripe_subscription_id,
        }

    async def list_catalog(self) -> dict[str, Any]:
        self._require_agency()
        offers = await checkout_svc.list_offers(self.db, self.scope.organization_id)
        addons = await checkout_svc.list_addons(self.db, self.scope.organization_id)
        onetime = await checkout_svc.list_onetime_addons(self.db, self.scope.organization_id)
        offers_out = [checkout_svc.offer_to_dict(offer) for offer in offers]
        summaries = await checkout_svc.pricing_summary_map(self.db, self.scope.organization_id)
        for offer, out in zip(offers, offers_out, strict=False):
            out["bank_discount_percent"] = settings.bank_discount_percent
            out["annual_price_multiplier"] = settings.annual_price_multiplier
            summary = summaries.get(str(offer.id))
            out["pricing_summary"] = summary
            out["pricing_display"] = checkout_svc.pricing_display_for(offer, summary)
        return {
            "offers": offers_out,
            "addons": [checkout_svc.addon_row_to_dict(addon) for addon in addons],
            "onetime_addons": [checkout_svc.onetime_row_to_dict(item) for item in onetime],
        }

    async def seed_offers(self) -> list[Any]:
        self._require_agency()
        return await checkout_svc.seed_offers(self.db, self.scope.organization_id)

    async def delete_offer(self, offer_id: uuid.UUID) -> None:
        self._require_agency()
        offer = (
            await self.db.execute(
                select(Offer).where(
                    Offer.id == offer_id, Offer.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if offer is None:
            raise NotFound("offer not found")
        await self.db.delete(offer)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_deleted",
            impersonated=self.scope.impersonating,
            target_type="offer",
            target_id=str(offer_id),
        )

    async def offer_out(self, offer: Offer) -> dict[str, Any]:
        out = checkout_svc.offer_to_dict(offer)
        summaries = await checkout_svc.pricing_summary_map(self.db, self.scope.organization_id)
        summary = summaries.get(str(offer.id))
        out["pricing_summary"] = summary
        out["pricing_display"] = checkout_svc.pricing_display_for(offer, summary)
        return out

    async def list_links(self, status: str | None = None) -> list[LinkBundle]:
        self._require_agency()
        rows = await checkout_svc.list_links(self.db, self.scope.organization_id, status=status)
        contact_ids: set[uuid.UUID] = set()
        for link, _offer in rows:
            contact_id = (link.meta or {}).get("contact_id")
            if contact_id:
                try:
                    contact_ids.add(uuid.UUID(str(contact_id)))
                except (ValueError, TypeError):
                    continue
        contacts_by_id: dict[str, Contact] = {}
        if contact_ids:
            found = (
                (
                    await self.db.execute(
                        select(Contact).where(
                            Contact.id.in_(contact_ids),
                            Contact.org_id == self.scope.organization_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            contacts_by_id = {str(contact.id): contact for contact in found}
        bundles = []
        for link, offer in rows:
            contact_id = (link.meta or {}).get("contact_id")
            bundles.append(
                LinkBundle(
                    link=link,
                    offer=offer,
                    contact=contacts_by_id.get(contact_id) if contact_id else None,
                )
            )
        return bundles

    async def create_link(self, data: dict[str, Any]) -> LinkBundle:
        self._require_agency()
        expires_at = None
        if data.get("expires_in_days"):
            expires_at = datetime.now(UTC) + timedelta(days=data["expires_in_days"])
        contact_id = data.get("contact_id")
        if contact_id is None and data.get("opportunity_id") is not None:
            tied = await checkout_svc.resolve_contact_for_link(
                self.db,
                agency_org_id=self.scope.organization_id,
                opportunity_id=data["opportunity_id"],
            )
            if tied is None:
                raise BadRequest("opportunity not found")
            contact_id = tied.id
        try:
            link = await checkout_svc.create_link(
                self.db,
                agency_org_id=self.scope.organization_id,
                offer_id=data["offer_id"],
                billing_mode=data.get("billing_mode"),
                custom_amount_cents=data.get("custom_amount_cents"),
                addons=data.get("addons"),
                onetime_addons=data.get("onetime_addons"),
                client_ref=data.get("client_ref"),
                prefill_email=data.get("prefill_email"),
                contact_id=contact_id,
                created_by=self.scope.actor,
                expires_at=expires_at,
                onboarding=data.get("onboarding"),
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        offer = await checkout_svc.get_offer(self.db, link.offer_id, self.scope.organization_id)
        contact = None
        if contact_id is not None:
            contact = await checkout_svc.resolve_contact_for_link(
                self.db, agency_org_id=self.scope.organization_id, contact_id=contact_id
            )
        return LinkBundle(link=link, offer=offer, contact=contact)

    async def client_overview(self, client_org_id: uuid.UUID) -> dict[str, Any]:
        self._require_agency()
        rows = await checkout_svc.list_links_for_client(
            self.db, self.scope.organization_id, client_org_id
        )
        offers = await checkout_svc.list_offers(self.db, self.scope.organization_id)
        return {
            "client_org_id": str(client_org_id),
            "rows": [LinkBundle(link=link, offer=offer) for link, offer in rows],
            "offers": offers,
        }

    async def void_link(self, link_id: uuid.UUID) -> LinkBundle:
        self._require_agency()
        link = await checkout_svc.void_link(self.db, link_id, self.scope.organization_id)
        if link is None:
            raise NotFound("link not found")
        offer = await checkout_svc.get_offer(self.db, link.offer_id, self.scope.organization_id)
        contact_id = (link.meta or {}).get("contact_id")
        contact = None
        if contact_id:
            contact = await checkout_svc.resolve_contact_for_link(
                self.db,
                agency_org_id=self.scope.organization_id,
                contact_id=uuid.UUID(str(contact_id)),
            )
        return LinkBundle(link=link, offer=offer, contact=contact)

    async def create_offer(self, data: dict[str, Any]) -> Offer:
        self._require_agency()
        pricing_summary = data.get("pricing_summary")
        try:
            offer = await checkout_svc.create_offer(
                self.db,
                agency_org_id=self.scope.organization_id,
                name=data["name"],
                key=data.get("key"),
                summary=data.get("summary"),
                monthly_cents=data.get("monthly_cents", 0),
                currency=data.get("currency", "usd"),
                billing_modes=data.get("billing_modes"),
                value_stack=data.get("value_stack"),
                guarantee=data.get("guarantee"),
                funnel_key=data.get("funnel_key"),
                created_by=self.scope.actor,
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if pricing_summary is not None:
            await checkout_svc.set_pricing_summary(
                self.db, offer.id, self.scope.organization_id, pricing_summary
            )
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_created",
            impersonated=self.scope.impersonating,
            target_type="offer",
            target_id=str(offer.id),
        )
        return offer

    async def update_offer(self, offer_id: uuid.UUID, data: dict[str, Any]) -> Offer:
        self._require_agency()
        fields = dict(data)
        pricing_set = "pricing_summary" in fields
        pricing_val = fields.pop("pricing_summary", None)
        try:
            offer = await checkout_svc.update_offer(
                self.db, offer_id, self.scope.organization_id, fields=fields
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if offer is None:
            raise NotFound("offer not found")
        if pricing_set:
            await checkout_svc.set_pricing_summary(
                self.db, offer_id, self.scope.organization_id, pricing_val
            )
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_updated",
            impersonated=self.scope.impersonating,
            target_type="offer",
            target_id=str(offer_id),
        )
        return offer

    async def create_addon(self, data: dict[str, Any]) -> Any:
        self._require_agency()
        try:
            addon = await checkout_svc.create_addon(
                self.db,
                agency_org_id=self.scope.organization_id,
                name=data["name"],
                key=data.get("key"),
                summary=data.get("summary"),
                monthly_cents=data.get("monthly_cents", 0),
                allowed_modes=data.get("allowed_modes"),
                onboarding_steps=data.get("onboarding_steps"),
                currency=data.get("currency", "usd"),
                created_by=self.scope.actor,
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_addon_created",
            impersonated=self.scope.impersonating,
            target_type="offer_addon",
            target_id=str(addon.id),
        )
        return addon

    async def update_addon(self, addon_id: uuid.UUID, fields: dict[str, Any]) -> Any:
        self._require_agency()
        try:
            addon = await checkout_svc.update_addon(
                self.db, addon_id, self.scope.organization_id, fields=fields
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if addon is None:
            raise NotFound("add-on not found")
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_addon_updated",
            impersonated=self.scope.impersonating,
            target_type="offer_addon",
            target_id=str(addon_id),
        )
        return addon

    async def delete_addon(self, addon_id: uuid.UUID) -> None:
        self._require_agency()
        try:
            removed = await checkout_svc.delete_addon(self.db, addon_id, self.scope.organization_id)
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if not removed:
            raise NotFound("add-on not found")
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_addon_deleted",
            impersonated=self.scope.impersonating,
            target_type="offer_addon",
            target_id=str(addon_id),
        )

    async def create_onetime(self, data: dict[str, Any]) -> Any:
        self._require_agency()
        try:
            upsell = await checkout_svc.create_onetime_addon(
                self.db,
                agency_org_id=self.scope.organization_id,
                name=data["name"],
                key=data.get("key"),
                summary=data.get("summary"),
                amount_cents=data.get("amount_cents", 0),
                prepay_amount_cents=data.get("prepay_amount_cents", 0),
                prepay_modes=data.get("prepay_modes"),
                assumed_close=data.get("assumed_close"),
                onboarding_steps=data.get("onboarding_steps"),
                currency=data.get("currency", "usd"),
                created_by=self.scope.actor,
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_onetime_addon_created",
            impersonated=self.scope.impersonating,
            target_type="offer_onetime_addon",
            target_id=str(upsell.id),
        )
        return upsell

    async def update_onetime(self, addon_id: uuid.UUID, fields: dict[str, Any]) -> Any:
        self._require_agency()
        try:
            upsell = await checkout_svc.update_onetime_addon(
                self.db, addon_id, self.scope.organization_id, fields=fields
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if upsell is None:
            raise NotFound("upsell not found")
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_onetime_addon_updated",
            impersonated=self.scope.impersonating,
            target_type="offer_onetime_addon",
            target_id=str(addon_id),
        )
        return upsell

    async def delete_onetime(self, addon_id: uuid.UUID) -> None:
        self._require_agency()
        try:
            removed = await checkout_svc.delete_onetime_addon(
                self.db, addon_id, self.scope.organization_id
            )
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        if not removed:
            raise NotFound("upsell not found")
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="offer_onetime_addon_deleted",
            impersonated=self.scope.impersonating,
            target_type="offer_onetime_addon",
            target_id=str(addon_id),
        )
