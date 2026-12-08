from __future__ import annotations
from src.core.config import settings as product_settings
import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.checkout import CheckoutLink
from src.core.models.checkout import Offer as CatalogOfferRow
from src.core.models.crm import Contact, Opportunity
from src.core.models.proposal import Proposal
from src.core.scope import Scope
from src.integrations import docuseal
from src.services import checkout as checkout_svc
from src.services import offers as offers_catalog
from src.services import proposal_pricing, proposal_scope
from src.services._errors import BadGateway, BadRequest, Conflict, InvalidInput, NotFound
from src.services.checkout import CheckoutError
from src.services.timeline import record

logger = logging.getLogger(__name__)
_STATUS_RANK = {"draft": 0, "sent": 1, "viewed": 2, "declined": 3, "signed": 4}
_RESEND_NOT_SUPPORTED_DETAIL = {
    "code": "resend_not_supported",
    "message": "The signing engine can't email this proposal - copy the signing link instead, or regenerate with send_email.",
}


@dataclass(frozen=True, slots=True)
class ProposalBundle:
    proposal: Proposal
    paid_map: dict[str, bool]


def checkout_token(proposal: Proposal) -> str | None:
    checkout = (proposal.pricing or {}).get("checkout") or {}
    token = checkout.get("token")
    return str(token) if token else None


def master_template_detail(offer_row: CatalogOfferRow | None, *, reason: str) -> dict:
    detail: dict = {
        "code": "template_not_connected",
        "message": "The master service agreement isn't connected yet - set DOCUSEAL_MASTER_TEMPLATE_ID to the single-signer agreement template in the signing engine, then generate again.",
        "reason": reason,
    }
    if offer_row is not None:
        detail["offer_key"] = offer_row.key
        detail["offer_name"] = offer_row.name
    return detail


def public_checkout_url(token: str) -> str:
    base = (settings.checkout_public_base_url or "https://example.com").rstrip("/")
    return f"{base}/checkout/{token}"


class ProposalWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list_offers(self) -> dict[str, Any]:
        org_id = self.scope.organization_id
        offers = [
            offer for offer in await checkout_svc.list_offers(self.db, org_id) if offer.active
        ]
        addon_catalog = await checkout_svc.resolve_addon_catalog(self.db, org_id)
        onetime_catalog = await checkout_svc.resolve_onetime_catalog(self.db, org_id)
        offers_out = [checkout_svc.offer_to_dict(offer) for offer in offers]
        summaries = await checkout_svc.pricing_summary_map(self.db, org_id)
        for offer, out in zip(offers, offers_out, strict=False):
            summary = summaries.get(str(offer.id))
            out["pricing_summary"] = summary
            out["pricing_display"] = checkout_svc.pricing_display_for(offer, summary)
        return {
            "offers": offers_out,
            "addons": [checkout_svc.addon_row_to_dict(addon) for addon in addon_catalog.values()],
            "onetime_addons": [
                checkout_svc.onetime_row_to_dict(item) for item in onetime_catalog.values()
            ],
        }

    async def generate(self, data: dict[str, Any]) -> ProposalBundle:
        org_id = self.scope.organization_id
        offer_row = (
            await self.db.execute(
                select(CatalogOfferRow).where(
                    CatalogOfferRow.org_id == org_id,
                    CatalogOfferRow.id == data["offer_id"],
                    CatalogOfferRow.active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if offer_row is None:
            raise NotFound("offer not found")
        master_template_id = int(settings.docuseal_master_template_id or 0)
        if master_template_id <= 0:
            raise Conflict(
                master_template_detail(
                    offer_row, reason="DOCUSEAL_MASTER_TEMPLATE_ID is not set (0)"
                )
            )
        prospect_role, template_name = await self._single_signer_template(master_template_id)
        contact = await self._load_contact(data["contact_id"])
        await self._validate_opportunity(data.get("opportunity_id"))
        prospect_name = data.get("prospect_name") or contact.full_name
        company = data["company"] if data.get("company") is not None else contact.company
        start = None
        if data.get("start_date"):
            try:
                start = date.fromisoformat(data["start_date"])
            except ValueError:
                raise BadRequest("start_date must be ISO (YYYY-MM-DD)") from None
        billing_mode = data.get("billing_mode") or offers_catalog.default_billing_mode(
            offer_row.billing_modes or []
        )
        try:
            link = await self._ensure_checkout_link(
                offer_row=offer_row,
                billing_mode=billing_mode,
                addons=data.get("addons") or [],
                onetime_addons=data.get("onetime_addons") or [],
                custom_amount_cents=data.get("custom_amount_cents"),
                contact=contact,
                client_ref=company or prospect_name,
            )
        except CheckoutError as exc:
            raise InvalidInput(str(exc)) from exc
        addon_catalog = await checkout_svc.resolve_addon_catalog(self.db, org_id)
        onetime_catalog = await checkout_svc.resolve_onetime_catalog(self.db, org_id)
        link_meta = link.meta or {}
        addon_rows = [
            addon_catalog[key] for key in link_meta.get("addons") or [] if key in addon_catalog
        ]
        onetime_rows = [
            onetime_catalog[key]
            for key in link_meta.get("onetime_addons") or []
            if key in onetime_catalog
        ]
        amount_due_now = checkout_svc._charge_preview_cents(
            link, offer_row, addon_catalog, onetime_catalog
        )
        pricing_summary = (await checkout_svc.pricing_summary_map(self.db, org_id)).get(
            str(offer_row.id)
        )
        scope_source = proposal_scope.scope_source_from_offer(offer_row)
        scope = await proposal_scope.generate_scope(
            self.db,
            org_id,
            contact_id=contact.id,
            contact_name=prospect_name,
            company=company,
            offer_name=offer_row.name,
            offer_key=offer_row.key,
            scope_source_text=scope_source,
        )
        pricing = proposal_pricing.build_pricing_v2(
            offer_row=offer_row,
            billing_mode=link.billing_mode,
            addon_rows=addon_rows,
            onetime_rows=onetime_rows,
            custom_amount_cents=link.custom_amount_cents,
            pricing_summary=pricing_summary,
            amount_due_now_cents=amount_due_now,
        )
        pricing["scope"] = scope
        checkout_url = public_checkout_url(link.token)
        pricing["checkout"] = {
            "token": link.token,
            "url": checkout_url,
            "amount_due_now_cents": amount_due_now,
            "catalog_offer_name": offer_row.name,
        }
        fields = proposal_pricing.build_prefill_v2(
            prospect_name=prospect_name,
            company=company,
            offer_row=offer_row,
            billing_mode=link.billing_mode,
            addon_rows=addon_rows,
            onetime_rows=onetime_rows,
            custom_amount_cents=link.custom_amount_cents,
            pricing_summary=pricing_summary,
            start_date=start,
            scope_text=str((scope or {}).get("scope") or ""),
        )
        proposal = await self._create_single_signer(
            contact=contact,
            opportunity_id=data.get("opportunity_id"),
            template_id=master_template_id,
            template_name=template_name or f"{product_settings.app_name} Master Service Agreement",
            prospect_role=prospect_role,
            fields=fields,
            pricing=pricing,
            meta_extra={
                "scope": scope,
                "checkout_url": checkout_url,
                "generator": "catalog_v2",
                "master_template_id": master_template_id,
            },
            send_email=bool(data.get("send_email")),
        )
        return ProposalBundle(proposal=proposal, paid_map={link.token: link.status == "paid"})

    async def create(self, data: dict[str, Any]) -> Proposal:
        contact = await self._load_contact(data["contact_id"])
        await self._validate_opportunity(data.get("opportunity_id"))
        template_id = data.get("template_id") or int(settings.docuseal_master_template_id or 0)
        if template_id <= 0:
            raise Conflict(
                master_template_detail(None, reason="DOCUSEAL_MASTER_TEMPLATE_ID is not set (0)")
            )
        prospect_role, template_name = await self._single_signer_template(template_id)
        fields = dict(data.get("fields") or {})
        fields.setdefault("Prospect Name", contact.full_name)
        if contact.company:
            fields.setdefault("Company", contact.company)
        return await self._create_single_signer(
            prospect_role=prospect_role,
            meta_extra={},
            contact=contact,
            opportunity_id=data.get("opportunity_id"),
            template_id=template_id,
            template_name=template_name,
            fields=fields,
            pricing=data.get("pricing") or {},
            send_email=bool(data.get("send_email", True)),
        )

    async def list_all(self) -> tuple[list[Proposal], dict[str, bool]]:
        rows = list(
            (
                await self.db.execute(
                    self.scope.select(Proposal).order_by(Proposal.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return (rows, await self._paid_map(rows))

    async def list_for_contact(
        self, contact_id: uuid.UUID
    ) -> tuple[list[Proposal], dict[str, bool]]:
        rows = list(
            (
                await self.db.execute(
                    self.scope.select(Proposal)
                    .where(Proposal.contact_id == contact_id)
                    .order_by(Proposal.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return (rows, await self._paid_map(rows))

    async def get(self, proposal_id: uuid.UUID) -> ProposalBundle:
        proposal = (
            await self.db.execute(self.scope.select(Proposal).where(Proposal.id == proposal_id))
        ).scalar_one_or_none()
        if proposal is None:
            raise NotFound("proposal not found")
        return ProposalBundle(proposal=proposal, paid_map=await self._paid_map([proposal]))

    async def send_email(self, proposal_id: uuid.UUID) -> dict[str, Any]:
        proposal = (
            await self.db.execute(self.scope.select(Proposal).where(Proposal.id == proposal_id))
        ).scalar_one_or_none()
        if proposal is None:
            raise NotFound("proposal not found")
        if _STATUS_RANK.get(proposal.status, 0) >= _STATUS_RANK["sent"]:
            return {"ok": True, "status": proposal.status}
        if (proposal.meta or {}).get("two_party"):
            raise Conflict("Create a new proposal using a single-signer template.")
        submitter_id = await self._prospect_submitter_id(proposal)
        if submitter_id is None:
            raise Conflict(_RESEND_NOT_SUPPORTED_DETAIL)
        sent = await docuseal.send_submitter_email(submitter_id)
        if sent is None:
            raise Conflict(_RESEND_NOT_SUPPORTED_DETAIL)
        proposal.status = "sent"
        proposal.sent_at = datetime.now(timezone.utc)
        await self.db.flush()
        template_name = (proposal.meta or {}).get("template_name")
        await record(
            self.db,
            org_id=proposal.org_id,
            contact_id=proposal.contact_id,
            kind="proposal_sent",
            body=f"Proposal sent: {template_name or f'template {proposal.docuseal_template_id}'}",
            actor="system",
            provider_message_id=f"docuseal:{proposal.docuseal_submission_id}"
            if proposal.docuseal_submission_id
            else None,
            meta={
                "proposal_id": str(proposal.id),
                "docuseal_submission_id": proposal.docuseal_submission_id,
                "signing_url": (proposal.urls or {}).get("signing_url"),
                "template_name": template_name,
            },
        )
        logger.info("proposal.send_email proposal=%s submitter=%s", proposal.id, submitter_id)
        return {"ok": True, "status": "sent"}

    async def _paid_map(self, proposals: list[Proposal]) -> dict[str, bool]:
        tokens = {token for token in (checkout_token(item) for item in proposals) if token}
        if not tokens:
            return {}
        rows = (
            await self.db.execute(
                select(CheckoutLink.token, CheckoutLink.status).where(
                    CheckoutLink.org_id == self.scope.organization_id,
                    CheckoutLink.token.in_(tokens),
                )
            )
        ).all()
        return {token: status == "paid" for token, status in rows}

    async def _load_contact(self, contact_id: uuid.UUID) -> Contact:
        contact = (
            await self.db.execute(
                select(Contact).where(
                    Contact.org_id == self.scope.organization_id, Contact.id == contact_id
                )
            )
        ).scalar_one_or_none()
        if contact is None:
            raise NotFound("contact not found")
        if not contact.email:
            raise BadRequest("contact has no email - required to send a proposal")
        return contact

    async def _validate_opportunity(self, opportunity_id: uuid.UUID | None) -> None:
        if opportunity_id is None:
            return
        exists = (
            await self.db.execute(
                select(Opportunity.id).where(
                    Opportunity.org_id == self.scope.organization_id,
                    Opportunity.id == opportunity_id,
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            raise NotFound("opportunity not found")

    async def _single_signer_template(self, template_id: int) -> tuple[str, str | None]:
        if not docuseal.is_configured():
            return ("Signer", None)
        template = await docuseal.get_template(template_id)
        if template is None:
            raise BadGateway("The signing template could not be loaded.")
        roles = template.get("submitters")
        if not isinstance(roles, list) or len(roles) != 1 or not isinstance(roles[0], dict):
            raise Conflict("Choose a template with exactly one signer.")
        role = roles[0].get("name")
        if not isinstance(role, str) or not role.strip():
            raise Conflict("The template signer must have a name.")
        return role.strip(), template.get("name")

    async def _ensure_checkout_link(
        self,
        *,
        offer_row: CatalogOfferRow,
        billing_mode: str,
        addons: list[str],
        onetime_addons: list[str],
        custom_amount_cents: int | None,
        contact: Contact,
        client_ref: str | None,
    ) -> CheckoutLink:
        requested_addons = {key for key in addons or [] if key}
        requested_onetime = {key for key in onetime_addons or [] if key}
        candidates = (
            (
                await self.db.execute(
                    select(CheckoutLink)
                    .where(
                        CheckoutLink.org_id == self.scope.organization_id,
                        CheckoutLink.offer_id == offer_row.id,
                        CheckoutLink.billing_mode == billing_mode,
                        CheckoutLink.status.in_(("active", "opened", "paid")),
                        CheckoutLink.meta["contact_id"].astext == str(contact.id),
                    )
                    .order_by(CheckoutLink.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        for candidate in candidates:
            meta = candidate.meta or {}
            if set(meta.get("addons") or []) != requested_addons:
                continue
            if set(meta.get("onetime_addons") or []) != requested_onetime:
                continue
            if (candidate.custom_amount_cents or None) != (custom_amount_cents or None):
                continue
            return candidate
        return await checkout_svc.create_link(
            self.db,
            agency_org_id=self.scope.organization_id,
            offer_id=offer_row.id,
            billing_mode=billing_mode,
            custom_amount_cents=custom_amount_cents,
            addons=sorted(requested_addons),
            onetime_addons=sorted(requested_onetime),
            contact_id=contact.id,
            created_by=self.scope.actor,
            prefill_email=contact.email,
            client_ref=client_ref,
        )

    async def _create_single_signer(
        self,
        *,
        contact: Contact,
        opportunity_id: uuid.UUID | None,
        template_id: int,
        template_name: str | None,
        prospect_role: str,
        fields: dict[str, str],
        pricing: dict,
        meta_extra: dict,
        send_email: bool,
    ) -> Proposal:
        submission = await docuseal.create_submission_from_template(
            template_id=template_id,
            submitter={"role": prospect_role, "name": contact.full_name, "email": contact.email},
            fields=fields,
            send_email=send_email,
        )
        now = datetime.now(timezone.utc)
        org_id = self.scope.organization_id
        base_meta = {
            "template_name": template_name,
            "prefilled_fields": list(fields.keys()),
            "prospect_role": prospect_role,
            **meta_extra,
        }
        if submission is None:
            proposal = Proposal(
                org_id=org_id,
                contact_id=contact.id,
                opportunity_id=opportunity_id,
                docuseal_template_id=template_id,
                status="draft",
                urls={
                    key: value
                    for key, value in {"checkout_url": meta_extra.get("checkout_url")}.items()
                    if value
                },
                pricing=pricing,
                meta={**base_meta, "docuseal_unavailable": True},
            )
            self.db.add(proposal)
            await self.db.flush()
            logger.warning(
                "proposal.draft org=%s contact=%s template=%s (DocuSeal unavailable)",
                org_id,
                contact.id,
                template_id,
            )
            return proposal
        urls: dict = {
            "signing_url": submission.get("signing_url"),
            "submitters": submission.get("submitters"),
        }
        if meta_extra.get("checkout_url"):
            urls["checkout_url"] = meta_extra["checkout_url"]
        proposal = Proposal(
            org_id=org_id,
            contact_id=contact.id,
            opportunity_id=opportunity_id,
            docuseal_template_id=template_id,
            docuseal_submission_id=submission.get("submission_id"),
            docuseal_slug=submission.get("slug"),
            status="sent" if send_email else "draft",
            sent_at=now if send_email else None,
            urls=urls,
            pricing=pricing,
            meta=base_meta,
        )
        self.db.add(proposal)
        await self.db.flush()
        if send_email:
            await record(
                self.db,
                org_id=org_id,
                contact_id=contact.id,
                kind="proposal_sent",
                body=f"Proposal sent: {template_name or f'template {template_id}'}",
                actor="system",
                provider_message_id=f"docuseal:{submission.get('submission_id')}"
                if submission.get("submission_id")
                else None,
                meta={
                    "proposal_id": str(proposal.id),
                    "docuseal_submission_id": submission.get("submission_id"),
                    "signing_url": submission.get("signing_url"),
                    "template_name": template_name,
                },
            )
        logger.info(
            "proposal.created org=%s contact=%s submission=%s status=%s checkout=%s",
            org_id,
            contact.id,
            submission.get("submission_id"),
            proposal.status,
            bool(meta_extra.get("checkout_url")),
        )
        return proposal

    async def _prospect_submitter_id(self, proposal: Proposal) -> int | None:
        if proposal.docuseal_submission_id is None:
            return None
        persisted = (proposal.urls or {}).get("submitters") or []
        prospect_slug = proposal.docuseal_slug or next(
            (
                item.get("slug")
                for item in persisted
                if isinstance(item, dict) and (not item.get("completed"))
            ),
            None,
        )
        submission = await docuseal.get_submission(proposal.docuseal_submission_id)
        if not submission:
            return None
        rows = submission.get("submitters") or []
        if len(rows) != 1:
            return None
        if prospect_slug:
            for item in rows:
                if item.get("slug") == prospect_slug and item.get("id") is not None:
                    return item.get("id")
        for item in rows:
            if not item.get("completed_at") and item.get("status") != "completed":
                return item.get("id")
        return None


class ProposalWebhook:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def ingest(self, payload: dict) -> dict[str, Any]:
        parsed = docuseal.parse_webhook(payload)
        status = parsed["status"]
        submission_id = parsed["submission_id"]
        slug = parsed["submitter_slug"]
        if not status:
            return {"ok": True, "ignored": parsed["event_type"]}
        proposal: Proposal | None = None
        if submission_id is not None:
            proposal = (
                await self.db.execute(
                    select(Proposal).where(Proposal.docuseal_submission_id == submission_id)
                )
            ).scalar_one_or_none()
        if proposal is None and slug:
            proposal = (
                await self.db.execute(select(Proposal).where(Proposal.docuseal_slug == slug))
            ).scalar_one_or_none()
        if proposal is None:
            logger.info(
                "docuseal_webhook: no proposal for submission=%s slug=%s event=%s",
                submission_id,
                slug,
                parsed["event_type"],
            )
            return {"ok": True, "matched": False}
        now = datetime.now(timezone.utc)
        prev_status = proposal.status
        prev_rank = _STATUS_RANK.get(prev_status, 0)
        new_rank = _STATUS_RANK.get(status, 0)
        proposal.meta = {**(proposal.meta or {}), "last_event": parsed["event_type"]}
        if new_rank <= prev_rank:
            await self.db.flush()
            logger.info(
                "docuseal_webhook: proposal=%s %s (no transition, event=%s current=%s)",
                proposal.id,
                status,
                parsed["event_type"],
                prev_status,
            )
            return {"ok": True, "matched": True, "status": prev_status, "transitioned": False}
        proposal.status = status
        if status == "sent" and proposal.sent_at is None:
            proposal.sent_at = now
        if status == "signed":
            proposal.signed_at = now
        if status == "declined":
            proposal.meta = {
                **(proposal.meta or {}),
                "declined_at": parsed.get("declined_at") or now.isoformat(),
            }
        await self.db.flush()
        activity_for = {
            "sent": ("proposal_sent", "Proposal sent"),
            "viewed": ("proposal_viewed", "Proposal viewed by the prospect"),
            "signed": ("proposal_signed", "Proposal signed"),
            "declined": ("proposal_declined", "Proposal declined"),
        }
        kind, body = activity_for[status]
        await record(
            self.db,
            org_id=proposal.org_id,
            contact_id=proposal.contact_id,
            kind=kind,
            body=body,
            actor="system",
            provider_message_id=f"docuseal:{status}:{submission_id}" if submission_id else None,
            meta={
                "proposal_id": str(proposal.id),
                "docuseal_submission_id": submission_id,
                "template_name": (proposal.meta or {}).get("template_name"),
            },
        )
        if status == "signed":
            await self._on_signed(proposal, submission_id)
        logger.info(
            "docuseal_webhook: proposal=%s %s->%s event=%s",
            proposal.id,
            prev_status,
            status,
            parsed["event_type"],
        )
        return {"ok": True, "matched": True, "status": status, "transitioned": True}

    async def _on_signed(self, proposal: Proposal, submission_id) -> None:
        try:
            from src.services.proposal_archive import archive_signed_pdf
        except ImportError:
            archive_signed_pdf = None
        if archive_signed_pdf is not None:
            try:
                archived = await archive_signed_pdf(self.db, proposal, submission_id=submission_id)
                if archived:
                    proposal.urls = {**(proposal.urls or {}), "archived_pdf": archived}
                    proposal.meta = {**(proposal.meta or {}), "archived_pdf": archived}
                    await self.db.flush()
            except Exception as exc:
                logger.warning(
                    "docuseal_webhook: archive_signed_pdf failed proposal=%s %s",
                    proposal.id,
                    str(exc)[:200],
                )
        if proposal.opportunity_id is not None:
            opp = (
                await self.db.execute(
                    select(Opportunity).where(
                        Opportunity.org_id == proposal.org_id,
                        Opportunity.id == proposal.opportunity_id,
                    )
                )
            ).scalar_one_or_none()
            if opp is not None:
                from src.services.lifecycle import advance_opportunity_to_won

                await advance_opportunity_to_won(self.db, opp=opp, source="proposal:signed")
        try:
            await self._notify_signed(proposal)
        except Exception as exc:
            logger.warning(
                "docuseal_webhook: signed alert failed proposal=%s %s", proposal.id, str(exc)[:200]
            )

    async def _notify_signed(self, proposal: Proposal) -> None:
        from src.services.team_chat_notify import notify_team

        contact = (
            await self.db.execute(
                select(Contact).where(
                    Contact.org_id == proposal.org_id, Contact.id == proposal.contact_id
                )
            )
        ).scalar_one_or_none()
        contact_name = (contact.full_name if contact else "") or "Unknown"
        company = (contact.company if contact else "") or ""
        title = (
            f"Proposal signed - {contact_name} ({company})"
            if company
            else f"Proposal signed - {contact_name}"
        )
        pricing = proposal.pricing or {}
        catalog = pricing.get("catalog") or {}
        offer_name = (
            catalog.get("offer_name")
            or pricing.get("offer_name")
            or (proposal.meta or {}).get("template_name")
            or "-"
        )
        checkout = pricing.get("checkout") or {}
        investment = pricing.get("pricing_display") or pricing.get("investment_display") or "-"
        due_cents = pricing.get("amount_due_now_cents")
        if due_cents is None:
            due_cents = checkout.get("amount_due_now_cents")
        due_now = proposal_pricing.dollars(due_cents) if due_cents is not None else "-"
        paid_label = "-"
        token = checkout.get("token")
        if token:
            status = (
                await self.db.execute(
                    select(CheckoutLink.status).where(
                        CheckoutLink.org_id == proposal.org_id, CheckoutLink.token == str(token)
                    )
                )
            ).scalar_one_or_none()
            if status is not None:
                paid_label = "Yes" if status == "paid" else "No"
        base = (settings.app_base_url or "").strip().rstrip("/")
        text = (
            f"[View in {product_settings.app_name}]({base}/dashboard/contacts/{proposal.contact_id})"
            if base
            else ""
        )
        await notify_team(
            channel=proposal_pricing.DEAL_ALERTS_CHANNEL,
            text=title,
            attachments=[
                {
                    "fallback": title,
                    "color": "#36a64f",
                    "title": title,
                    "text": text,
                    "fields": [
                        {"short": True, "title": "Offer", "value": offer_name},
                        {"short": True, "title": "Investment", "value": investment},
                        {"short": True, "title": "Due now", "value": due_now},
                        {"short": True, "title": "Checkout paid?", "value": paid_label},
                    ],
                }
            ],
        )
