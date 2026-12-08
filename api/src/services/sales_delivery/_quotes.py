from __future__ import annotations
import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from src.core.config import settings
from src.core.models.crm import Opportunity
from src.core.models.lean_fsm import Job, Quote
from src.core.permissions import audit
from src.core.scope import Scope
from src.integrations import docuseal
from src.services._errors import BadGateway, Conflict, NotFound
from src.services.automations import emit_event
from src.services.lean_billing import compute_totals, normalize_line_items
from src.services.sales_delivery._lookups import next_number, require_contact
from src.services.timeline import record

logger = logging.getLogger(__name__)
UTC = timezone.utc


class QuoteWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(
        self, *, status: str | None = None, contact_id: uuid.UUID | None = None
    ) -> list[Quote]:
        statement = self.scope.select(Quote)
        if status:
            statement = statement.where(Quote.status == status)
        if contact_id is not None:
            statement = statement.where(Quote.contact_id == contact_id)
        return list(
            (await self.db.execute(statement.order_by(Quote.number.desc()))).scalars().all()
        )

    async def get(self, quote_id: uuid.UUID) -> Quote:
        quote = (
            await self.db.execute(self.scope.select(Quote).where(Quote.id == quote_id))
        ).scalar_one_or_none()
        if quote is None:
            raise NotFound("quote not found")
        return quote

    async def create(self, data: dict[str, Any]) -> Quote:
        await require_contact(self.scope, data["contact_id"])
        if data.get("opportunity_id") is not None:
            await self._require_opportunity(data["opportunity_id"])
        items = normalize_line_items(list(data.get("line_items") or []))
        totals = compute_totals(items)
        quote = Quote(
            org_id=self.scope.organization_id,
            contact_id=data["contact_id"],
            opportunity_id=data.get("opportunity_id"),
            number=await next_number(self.scope, Quote),
            title=data.get("title"),
            status="draft",
            line_items=items,
            currency=data.get("currency", "usd"),
            valid_until=data.get("valid_until"),
            **totals,
        )
        self.db.add(quote)
        await self.db.flush()
        await self.db.refresh(quote)
        return quote

    async def update(self, quote_id: uuid.UUID, data: dict[str, Any]) -> Quote:
        quote = await self._locked_get(quote_id)
        if quote.status != "draft":
            raise Conflict(f"cannot edit a {quote.status} quote")
        if "title" in data:
            quote.title = data["title"]
        if "valid_until" in data:
            quote.valid_until = data["valid_until"]
        if "line_items" in data and data["line_items"] is not None:
            quote.line_items = normalize_line_items(list(data["line_items"]))
            totals = compute_totals(quote.line_items)
            quote.subtotal_cents = totals["subtotal_cents"]
            quote.tax_cents = totals["tax_cents"]
            quote.total_cents = totals["total_cents"]
        await self.db.flush()
        return quote

    async def delete(self, quote_id: uuid.UUID) -> None:
        quote = await self._locked_get(quote_id)
        if quote.status != "draft":
            raise Conflict(f"cannot delete a {quote.status} quote")
        await self.db.delete(quote)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="quote_deleted",
            impersonated=self.scope.impersonating,
            target_type="quote",
            target_id=str(quote_id),
        )

    async def _locked_get(self, quote_id: uuid.UUID) -> Quote:
        quote = (
            await self.db.execute(
                self.scope.select(Quote)
                .where(Quote.id == quote_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if quote is None:
            raise NotFound("quote not found")
        return quote

    async def send(self, quote_id: uuid.UUID, template_id: int | None = None) -> Quote:
        quote = await self._locked_get(quote_id)
        if quote.status not in ("draft", "sent"):
            raise Conflict(f"cannot send a {quote.status} quote")
        contact = await require_contact(self.scope, quote.contact_id)
        if not contact.email:
            raise Conflict("quote contact has no email recipient")
        tpl_id = template_id or settings.docuseal_master_template_id
        if not docuseal.is_configured():
            raise Conflict("signing not configured")
        if not tpl_id:
            raise Conflict("signing template not configured")
        now = datetime.now(UTC)
        try:
            submission = await docuseal.create_submission_from_template(
                template_id=tpl_id,
                submitter={
                    "name": contact.full_name,
                    "email": contact.email,
                    "role": "First Party",
                },
                fields={
                    "Prospect Name": contact.full_name,
                    "Investment": f"${quote.total_cents / 100:.2f}",
                },
                send_email=True,
            )
        except Exception as exc:
            raise BadGateway("signing send failed") from exc
        sub_id = submission.get("submission_id") if isinstance(submission, dict) else None
        slug = submission.get("slug") if isinstance(submission, dict) else None
        if (
            not isinstance(sub_id, int)
            or isinstance(sub_id, bool)
            or sub_id <= 0
            or (not isinstance(slug, str))
            or (not slug.strip())
        ):
            raise BadGateway("signing send failed")
        quote.docuseal_submission_id = sub_id
        quote.docuseal_slug = slug
        quote.meta = {**(quote.meta or {}), "docuseal_signing_url": submission.get("signing_url")}
        quote.status = "sent"
        quote.sent_at = now
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=quote.contact_id,
            kind="quote_sent",
            body=f"Quote #{quote.number} sent (${quote.total_cents / 100:.2f})",
            actor="system",
            meta={
                "quote_id": str(quote.id),
                "number": quote.number,
                "total_cents": quote.total_cents,
            },
        )
        return quote

    async def approve(self, quote_id: uuid.UUID) -> Quote:
        quote = await self._locked_get(quote_id)
        if quote.status in ("approved", "converted"):
            return quote
        quote.status = "approved"
        quote.approved_at = datetime.now(UTC)
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=quote.contact_id,
            kind="quote_approved",
            body=f"Quote #{quote.number} approved",
            actor="system",
            meta={
                "quote_id": str(quote.id),
                "number": quote.number,
                "total_cents": quote.total_cents,
            },
        )
        if quote.opportunity_id is not None:
            try:
                opp = (
                    await self.db.execute(
                        select(Opportunity).where(
                            Opportunity.org_id == self.scope.organization_id,
                            Opportunity.id == quote.opportunity_id,
                        )
                    )
                ).scalar_one_or_none()
                if opp is not None and opp.status != "won":
                    opp.status = "won"
                    opp.value = float(quote.total_cents) / 100.0
                    await self.db.flush()
            except Exception as exc:
                logger.warning("quote.approve.opp_hook %s", str(exc)[:200])
        await emit_event(
            self.db,
            org_id=self.scope.organization_id,
            event="quote_approved",
            data={
                "contact_id": str(quote.contact_id),
                "quote_id": str(quote.id),
                "number": quote.number,
                "total_cents": quote.total_cents,
            },
        )
        return quote

    async def decline(self, quote_id: uuid.UUID) -> Quote:
        quote = await self._locked_get(quote_id)
        if quote.status == "converted":
            raise Conflict("cannot decline a converted quote")
        quote.status = "declined"
        quote.declined_at = datetime.now(UTC)
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=quote.contact_id,
            kind="quote_declined",
            body=f"Quote #{quote.number} declined",
            actor="system",
            meta={"quote_id": str(quote.id), "number": quote.number},
        )
        return quote

    async def convert(self, quote_id: uuid.UUID, data: dict[str, Any]) -> Job:
        """Convert an approved quote into its one job."""
        quote = await self._locked_get(quote_id)
        if quote.status == "converted":
            existing = (
                (
                    await self.db.execute(
                        self.scope.select(Job)
                        .where(Job.quote_id == quote.id)
                        .order_by(Job.created_at.asc())
                    )
                )
                .scalars()
                .all()
            )
            if existing:
                return existing[0]
            raise Conflict("quote must be approved before converting")
        if quote.status != "approved":
            raise Conflict("quote must be approved before converting")
        job = Job(
            org_id=self.scope.organization_id,
            contact_id=quote.contact_id,
            quote_id=quote.id,
            title=data.get("title") or quote.title or f"Job from quote #{quote.number}",
            status="scheduled",
            address=data.get("address"),
            notes=data.get("notes"),
            recurrence=data.get("recurrence"),
        )
        self.db.add(job)
        quote.status = "converted"
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=quote.contact_id,
            kind="job_created",
            body=f"Job created from quote #{quote.number}",
            actor="system",
            meta={"job_id": str(job.id), "quote_id": str(quote.id)},
        )
        return job

    async def _require_opportunity(self, opportunity_id: uuid.UUID) -> None:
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
