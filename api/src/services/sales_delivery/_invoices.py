from __future__ import annotations
import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from src.connectors.models import ConnectorAccount
from src.core.config import settings
from src.core.models.lean_fsm import ClientInvoice, Job, Quote
from src.core.permissions import audit
from src.core.scope import Scope
from src.core.tenancy import AGENCY_ORG_ID
from src.services import rebilling, stripe_connect
from src.services._errors import BadGateway, Conflict, NotFound
from src.services.lean_billing import compute_totals, normalize_line_items
from src.services.sales_delivery._lookups import next_number, require_contact
from src.services.timeline import record

logger = logging.getLogger(__name__)
UTC = timezone.utc
INVOICEABLE_QUOTE_STATUSES = ("approved", "converted")


class InvoiceWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(
        self, *, status: str | None = None, contact_id: uuid.UUID | None = None
    ) -> list[ClientInvoice]:
        statement = self.scope.select(ClientInvoice)
        if status:
            statement = statement.where(ClientInvoice.status == status)
        if contact_id is not None:
            statement = statement.where(ClientInvoice.contact_id == contact_id)
        return list(
            (await self.db.execute(statement.order_by(ClientInvoice.number.desc()))).scalars().all()
        )

    async def get(self, invoice_id: uuid.UUID) -> ClientInvoice:
        invoice = (
            await self.db.execute(
                self.scope.select(ClientInvoice).where(ClientInvoice.id == invoice_id)
            )
        ).scalar_one_or_none()
        if invoice is None:
            raise NotFound("invoice not found")
        return invoice

    async def create(self, data: dict[str, Any]) -> ClientInvoice:
        contact = await require_contact(self.scope, data["contact_id"])
        job = None
        if data.get("job_id") is not None:
            job = await self._require_job(data["job_id"])
            if job.contact_id != contact.id:
                raise Conflict("job belongs to a different contact")
        if data.get("quote_id") is not None:
            quote = await self._require_quote(data["quote_id"])
            if quote.status not in INVOICEABLE_QUOTE_STATUSES:
                raise Conflict(f"cannot invoice a {quote.status} quote")
            if quote.contact_id != contact.id:
                raise Conflict("quote belongs to a different contact")
            if job is not None and job.quote_id is not None and (job.quote_id != quote.id):
                raise Conflict("job and quote disagree")
        items = normalize_line_items(list(data.get("line_items") or []))
        totals = compute_totals(items)
        invoice = ClientInvoice(
            org_id=self.scope.organization_id,
            contact_id=data["contact_id"],
            job_id=data.get("job_id"),
            quote_id=data.get("quote_id"),
            number=await next_number(self.scope, ClientInvoice),
            status="draft",
            line_items=items,
            currency=data.get("currency", "usd"),
            application_fee_cents=data.get("application_fee_cents"),
            **totals,
        )
        self.db.add(invoice)
        await self.db.flush()
        await self.db.refresh(invoice)
        return invoice

    async def _locked_get(self, invoice_id: uuid.UUID) -> ClientInvoice:
        invoice = (
            await self.db.execute(
                self.scope.select(ClientInvoice)
                .where(ClientInvoice.id == invoice_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if invoice is None:
            raise NotFound("invoice not found")
        return invoice

    async def send(self, invoice_id: uuid.UUID) -> ClientInvoice:
        invoice = await self._locked_get(invoice_id)
        if invoice.status not in ("draft", "sent"):
            raise Conflict(f"cannot send a {invoice.status} invoice")
        if invoice.status == "sent" and invoice.stripe_invoice_id:
            return invoice
        acct_id = await self._connected_account_id()
        platform_direct = acct_id is None and self._platform_direct_allowed()
        if acct_id and (not stripe_connect.is_configured()):
            raise Conflict("stripe connect not configured")
        if not acct_id and (not platform_direct):
            raise Conflict("org has no connected stripe account (onboard first)")
        contact = await require_contact(self.scope, invoice.contact_id)
        if platform_direct:
            fee_cents = None
        else:
            fee_cents = rebilling.resolve_application_fee_cents(
                explicit_cents=invoice.application_fee_cents,
                org_settings=getattr(self.scope.organization, "settings", None),
                total_cents=invoice.total_cents,
            )
        invoice.application_fee_cents = fee_cents
        try:
            client = self._stripe_client(acct_id)
            customer = client.ensure_customer(
                name=contact.full_name, email=contact.email, contact_id=str(contact.id)
            )
            stripe_lines = stripe_connect.build_stripe_line_items(invoice.line_items)
            finalized = client.create_and_send_invoice(
                customer_id=customer["id"],
                line_items=stripe_lines,
                currency=invoice.currency,
                application_fee_cents=fee_cents,
                org_id=str(self.scope.organization_id),
                invoice_ref=str(invoice.id),
            )
        except stripe_connect.StripeError as exc:
            logger.warning("client_invoice.send.stripe_error %s", str(exc)[:200])
            raise BadGateway("stripe error") from exc
        invoice.status = "sent"
        invoice.sent_at = datetime.now(UTC)
        invoice.stripe_invoice_id = finalized.get("id")
        invoice.stripe_customer_id = customer.get("id")
        invoice.hosted_invoice_url = finalized.get("hosted_invoice_url")
        invoice.connected_account_id = acct_id
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=invoice.contact_id,
            kind="client_invoice_sent",
            body=f"Invoice #{invoice.number} sent (${invoice.total_cents / 100:.2f})",
            actor="system",
            meta={"invoice_id": str(invoice.id), "stripe_invoice_id": invoice.stripe_invoice_id},
        )
        return invoice

    async def void(self, invoice_id: uuid.UUID) -> ClientInvoice:
        invoice = await self._locked_get(invoice_id)
        if invoice.status == "paid":
            raise Conflict("cannot void a paid invoice")
        if invoice.status == "void":
            return invoice
        if invoice.stripe_invoice_id:
            owning = invoice.connected_account_id
            if owning:
                if not stripe_connect.is_configured():
                    raise Conflict("stripe connect not configured")
                client = stripe_connect.StripeConnect(connected_account_id=owning)
            else:
                current = await self._connected_account_id()
                if current:
                    if not stripe_connect.is_configured():
                        raise Conflict("stripe connect not configured")
                    client = stripe_connect.StripeConnect(connected_account_id=current)
                elif self._platform_direct_allowed():
                    client = stripe_connect.StripeConnect.for_platform()
                else:
                    raise Conflict("org has no connected stripe account (onboard first)")
            try:
                confirmed = client.void_invoice(invoice.stripe_invoice_id)
            except stripe_connect.StripeError as exc:
                logger.warning("client_invoice.void.stripe_error %s", str(exc)[:200])
                raise BadGateway("stripe void failed") from exc
            if (
                not isinstance(confirmed, dict)
                or confirmed.get("id") != invoice.stripe_invoice_id
                or confirmed.get("status") != "void"
            ):
                logger.warning(
                    "client_invoice.void.unconfirmed stripe_invoice=%s confirmed=%s",
                    invoice.stripe_invoice_id,
                    str(confirmed)[:200],
                )
                raise BadGateway("stripe void failed")
        invoice.status = "void"
        await self.db.flush()
        return invoice

    async def delete(self, invoice_id: uuid.UUID) -> None:
        invoice = await self._locked_get(invoice_id)
        if invoice.status not in ("draft", "void"):
            raise Conflict(f"cannot delete a {invoice.status} invoice; void it instead")
        if invoice.stripe_invoice_id:
            raise Conflict("cannot delete an invoice that was sent to Stripe; void it instead")
        await self.db.delete(invoice)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="client_invoice_deleted",
            impersonated=self.scope.impersonating,
            target_type="client_invoice",
            target_id=str(invoice_id),
            meta={"number": invoice.number, "status": invoice.status},
        )

    async def onboard(
        self, *, return_url: str | None, refresh_url: str | None, owner_email: str | None
    ) -> dict[str, Any]:
        if self._platform_direct_allowed():
            raise Conflict("The managing workspace uses its own Stripe account for invoices.")
        if not stripe_connect.is_configured():
            raise Conflict("stripe connect not configured")
        account = (
            await self.db.execute(
                select(ConnectorAccount).where(
                    ConnectorAccount.org_id == self.scope.organization_id,
                    ConnectorAccount.provider == "stripe_connect",
                )
            )
        ).scalar_one_or_none()
        base = (settings.public_base_url or "").rstrip("/")
        resolved_return = return_url or f"{base}/settings/payments?connect=done"
        resolved_refresh = refresh_url or f"{base}/settings/payments?connect=refresh"
        try:
            client = stripe_connect.StripeConnect()
            account_id = account.external_account_id if account else None
            if not account_id:
                created = client.create_express_account(
                    email=owner_email, org_id=str(self.scope.organization_id)
                )
                account_id = created["id"]
            link = client.create_account_link(
                account_id=account_id, refresh_url=resolved_refresh, return_url=resolved_return
            )
        except stripe_connect.StripeError as exc:
            logger.warning("connect.onboard.stripe_error %s", str(exc)[:200])
            raise BadGateway("stripe error") from exc
        if account is None:
            self.db.add(
                ConnectorAccount(
                    org_id=self.scope.organization_id,
                    provider="stripe_connect",
                    external_account_id=account_id,
                    meta={"onboarding": "started"},
                )
            )
        else:
            account.external_account_id = account_id
        await self.db.flush()
        return {"account_id": account_id, "onboarding_url": link.get("url")}

    def _platform_direct_allowed(self) -> bool:
        return self.scope.organization_id == AGENCY_ORG_ID and stripe_connect.platform_configured()

    def _stripe_client(self, acct_id: str | None) -> stripe_connect.StripeConnect:
        if acct_id:
            return stripe_connect.StripeConnect(connected_account_id=acct_id)
        if not self._platform_direct_allowed():
            raise stripe_connect.StripeError("org has no connected stripe account")
        return stripe_connect.StripeConnect.for_platform()

    async def _connected_account_id(self) -> str | None:
        account = (
            await self.db.execute(
                select(ConnectorAccount).where(
                    ConnectorAccount.org_id == self.scope.organization_id,
                    ConnectorAccount.provider == "stripe_connect",
                )
            )
        ).scalar_one_or_none()
        return account.external_account_id if account else None

    async def _require_job(self, job_id: uuid.UUID) -> Job:
        job = (
            await self.db.execute(self.scope.select(Job).where(Job.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            raise NotFound("job not found")
        return job

    async def _require_quote(self, quote_id: uuid.UUID) -> Quote:
        quote = (
            await self.db.execute(self.scope.select(Quote).where(Quote.id == quote_id))
        ).scalar_one_or_none()
        if quote is None:
            raise NotFound("quote not found")
        return quote
