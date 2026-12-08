from __future__ import annotations
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
import stripe
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors.models import ConnectorAccount
from src.core.config import settings
from src.core.models.activity import Activity
from src.core.models.billing import BillingProfile, LeadCharge
from src.core.models.organization import Organization, OrgMember
from src.core.tenancy import AGENCY_ORG_ID
from src.services._errors import BadGateway, BadRequest, Conflict, Forbidden, InvalidInput, NotFound

logger = logging.getLogger(__name__)
UTC = timezone.utc
ENDPOINT_SUBSCRIBED_MEASURED_AT = "2026-09-24"
ENDPOINT_SUBSCRIBED_EVENTS = frozenset(
    {
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.deleted",
        "customer.subscription.updated",
        "invoice.paid",
        "invoice.payment_failed",
        "payment_intent.payment_failed",
        "payment_intent.succeeded",
        "charge.refunded",
        "refund.updated",
    }
)
EVENT_DISPOSITIONS: dict[str, str] = {
    "invoice.paid": "handled_here",
    "invoice.payment_failed": "handled_here",
    "customer.subscription.updated": "handled_here",
    "customer.subscription.deleted": "handled_here",
    "customer.subscription.created": "handled_here",
    "payment_intent.succeeded": "handled_here",
    "payment_intent.payment_failed": "handled_here",
    "checkout.session.completed": "owned_by:media,funnels",
    "invoice.finalized": "dormant",
    "invoice.payment_succeeded": "dormant",
    "setup_intent.succeeded": "dormant",
    "charge.refunded": "handled_here",
    "refund.updated": "handled_here",
    "charge.dispute.created": "dormant",
    "charge.dispute.updated": "dormant",
    "charge.dispute.closed": "dormant",
    "charge.failed": "dormant",
}


def stripe_configured() -> bool:
    key = (settings.stripe_secret_key or "").strip()
    return key.startswith("sk_") and key not in ("",)


def configure_stripe_client() -> None:
    stripe.api_key = settings.stripe_secret_key


async def resolve_org_id(customer_id: str | None, db: AsyncSession) -> uuid.UUID | None:
    if not customer_id:
        return None
    row = (
        await db.execute(
            select(Organization.id).where(Organization.stripe_customer_id == customer_id)
        )
    ).scalar_one_or_none()
    if row:
        return row
    from src.core.models.billing import BillingProfile as Profile

    return (
        await db.execute(select(Profile.org_id).where(Profile.stripe_customer_id == customer_id))
    ).scalar_one_or_none()


async def write_invoice_activity(event_type: str, invoice: dict, db: AsyncSession) -> bool:
    customer_id = invoice.get("customer")
    metadata = invoice.get("metadata") or {}
    org_id: uuid.UUID | None = None
    org_meta = metadata.get("org_id")
    if org_meta and org_meta != "synthetic":
        try:
            org_id = uuid.UUID(org_meta)
        except (ValueError, AttributeError):
            org_id = None
    if org_id is None:
        org_id = await resolve_org_id(customer_id, db)
    if org_id is None:
        logger.warning(
            "billing.webhook.unresolved_org event=%s customer=%s invoice=%s",
            event_type,
            customer_id,
            invoice.get("id"),
        )
        return False
    invoice_id = invoice.get("id") or ""
    provider_id = f"stripe_invoice:{invoice_id}"
    status_label = invoice.get("status") or event_type.split(".")[-1]
    amount = invoice.get("amount_due") or invoice.get("amount_paid") or 0
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    body = f"Invoice {status_label}: ${amount / 100:.2f}"
    meta = {
        "stripe_invoice_id": invoice_id,
        "stripe_customer_id": customer_id,
        "event_type": event_type,
        "status": invoice.get("status"),
        "amount_due": invoice.get("amount_due"),
        "amount_paid": invoice.get("amount_paid"),
        "currency": invoice.get("currency"),
        "hosted_invoice_url": invoice.get("hosted_invoice_url"),
    }
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_invoice",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )
    return True


async def write_checkout_reconcile_activity(event_type: str, obj: dict, db: AsyncSession) -> bool:
    customer_id = obj.get("customer")
    org_id = await resolve_org_id(customer_id, db)
    if org_id is None:
        logger.info(
            "billing.webhook.checkout_unresolved type=%s customer=%s obj=%s",
            event_type,
            customer_id,
            obj.get("id"),
        )
        return False
    obj_id = obj.get("id") or ""
    provider_id = f"stripe_{event_type.split('.')[0]}:{obj_id}"
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    amount = obj.get("amount") or obj.get("amount_received") or 0
    label = "Payment confirmed" if event_type.startswith("payment_intent") else "Card vaulted"
    body = f"Checkout {label}: ${amount / 100:.2f}" if amount else f"Checkout {label}"
    meta = {
        "event_type": event_type,
        "stripe_object_id": obj_id,
        "stripe_customer_id": customer_id,
        "status": obj.get("status"),
        "amount": amount,
        "checkout_token": (obj.get("metadata") or {}).get("checkout_token"),
    }
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_invoice",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )
    return True


def _failed_charge_invoice_ref(obj: dict) -> str | None:
    ref = obj.get("invoice")
    if isinstance(ref, dict):
        ref = ref.get("id")
    if isinstance(ref, str) and ref:
        return ref
    return None


async def write_failed_charge_activity(
    event_type: str, obj: dict, org_id: uuid.UUID, db: AsyncSession
) -> bool:
    obj_id = obj.get("id") or ""
    provider_id = f"stripe_{event_type.split('.')[0]}:{obj_id}:failed"
    amount = obj.get("amount") or 0
    body = f"Payment failed: ${amount / 100:.2f}" if amount else "Payment failed"
    if event_type.startswith("payment_intent"):
        failure_message = (obj.get("last_payment_error") or {}).get("message")
    else:
        failure_message = obj.get("failure_message")
    meta = {
        "event_type": event_type,
        "stripe_object_id": obj_id,
        "stripe_customer_id": obj.get("customer"),
        "status": obj.get("status"),
        "amount": amount,
        "invoice_id": _failed_charge_invoice_ref(obj),
        "failure_message": failure_message,
    }
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_invoice",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )
    return True


async def apply_failed_charge_lifecycle(event_type: str, obj: dict, db: AsyncSession) -> bool:
    from src.services import billing_lifecycle as lc

    org_id = await lifecycle_org_id(obj, db)
    if org_id is None:
        logger.info(
            "billing.lifecycle.unresolved_org type=%s customer=%s obj=%s",
            event_type,
            obj.get("customer"),
            obj.get("id"),
        )
        return False
    await lc.apply_payment_failed(db, org_id=org_id, source=event_type)
    await write_failed_charge_activity(event_type, obj, org_id, db)
    return True


async def customer_email(obj: dict, customer_id: str | None) -> str | None:
    email = obj.get("customer_email") or obj.get("receipt_email")
    if email:
        return str(email)
    billing = (obj.get("customer_details") or {}).get("email")
    if billing:
        return str(billing)
    if customer_id and stripe_configured():
        try:
            configure_stripe_client()
            cust = stripe.Customer.retrieve(customer_id)
            return cust.get("email")
        except Exception:
            return None
    return None


async def bridge_payment_to_won(event_type: str, obj: dict, db: AsyncSession) -> None:
    customer_id = obj.get("customer")
    metadata = obj.get("metadata") or {}
    org_id: uuid.UUID | None = None
    org_meta = metadata.get("org_id")
    if org_meta and org_meta != "synthetic":
        try:
            org_id = uuid.UUID(org_meta)
        except (ValueError, AttributeError):
            org_id = None
    if org_id is None:
        org_id = await resolve_org_id(customer_id, db)
    if org_id is None:
        logger.info(
            "billing.webhook.won_bridge_unresolved_org type=%s customer=%s", event_type, customer_id
        )
        return
    email = await customer_email(obj, customer_id)
    amount = obj.get("amount_paid") or obj.get("amount_received") or obj.get("amount") or None
    amount_cents = int(amount) if amount else None
    from src.services.lifecycle import mark_agency_opp_won_by_email, mark_paid_opportunity_won

    await mark_paid_opportunity_won(
        db, org_id=org_id, customer_email=email, source=event_type, amount_cents=amount_cents
    )
    await mark_agency_opp_won_by_email(
        db, customer_email=email, source=event_type, amount_cents=amount_cents
    )


_MALFORMED = object()


def _callback_meta_org_id(metadata: dict) -> Any:
    org_meta = (metadata or {}).get("org_id")
    if org_meta is None or (isinstance(org_meta, str) and (not org_meta.strip())):
        return None
    try:
        return uuid.UUID(str(org_meta))
    except (ValueError, AttributeError):
        return _MALFORMED


def _callback_meta_ref(metadata: dict) -> Any:
    ref = (metadata or {}).get("invoice_ref") or (metadata or {}).get("client_invoice_id")
    if ref is None or (isinstance(ref, str) and (not ref.strip())):
        return None
    try:
        return uuid.UUID(str(ref))
    except (ValueError, AttributeError):
        return _MALFORMED


async def _org_connected_account_id(db: AsyncSession, org_id: uuid.UUID) -> str | None:
    account = (
        await db.execute(
            select(ConnectorAccount).where(
                ConnectorAccount.org_id == org_id, ConnectorAccount.provider == "stripe_connect"
            )
        )
    ).scalar_one_or_none()
    return account.external_account_id if account else None


def _callback_targets_row(
    *,
    row_org_id: uuid.UUID,
    row_id: uuid.UUID,
    row_account_id: str | None,
    row_stripe_invoice_id: str | None,
    event_stripe_invoice_id: str | None,
    org_connected_account: str | None,
    metadata: dict,
    connected_account: str | None,
) -> bool:
    meta_org = _callback_meta_org_id(metadata)
    if meta_org is _MALFORMED or (meta_org is not None and meta_org != row_org_id):
        return False
    meta_ref = _callback_meta_ref(metadata)
    if meta_ref is _MALFORMED or (meta_ref is not None and meta_ref != row_id):
        return False
    if (
        event_stripe_invoice_id
        and row_stripe_invoice_id
        and (event_stripe_invoice_id != row_stripe_invoice_id)
    ):
        return False
    if row_account_id is not None:
        return connected_account == row_account_id
    if connected_account is None:
        return True
    return org_connected_account is not None and connected_account == org_connected_account


async def mark_client_invoice_paid(
    invoice: dict, connected_account: str | None, db: AsyncSession
) -> bool:
    from src.core.models.lean_fsm import ClientInvoice

    stripe_invoice_id = invoice.get("id")
    metadata = invoice.get("metadata") or {}
    invoice_ref = metadata.get("invoice_ref")
    row: ClientInvoice | None = None
    if stripe_invoice_id:
        row = (
            await db.execute(
                select(ClientInvoice).where(ClientInvoice.stripe_invoice_id == stripe_invoice_id)
            )
        ).scalar_one_or_none()
    if row is None and invoice_ref:
        try:
            row = (
                await db.execute(
                    select(ClientInvoice).where(ClientInvoice.id == uuid.UUID(invoice_ref))
                )
            ).scalar_one_or_none()
        except (ValueError, AttributeError):
            row = None
    if row is None:
        logger.info(
            "billing.webhook.client_invoice_unmatched stripe_invoice=%s ref=%s acct=%s",
            stripe_invoice_id,
            invoice_ref,
            connected_account,
        )
        return False
    org_account = await _org_connected_account_id(db, row.org_id)
    if not _callback_targets_row(
        row_org_id=row.org_id,
        row_id=row.id,
        row_account_id=row.connected_account_id,
        row_stripe_invoice_id=row.stripe_invoice_id,
        event_stripe_invoice_id=stripe_invoice_id,
        org_connected_account=org_account,
        metadata=metadata,
        connected_account=connected_account,
    ):
        logger.warning(
            "billing.webhook.client_invoice_target_mismatch stripe_invoice=%s ref=%s acct=%s",
            stripe_invoice_id,
            invoice_ref,
            connected_account,
        )
        return False
    if row.status == "paid":
        return True
    row.status = "paid"
    row.paid_at = datetime.now(timezone.utc)
    if stripe_invoice_id and (not row.stripe_invoice_id):
        row.stripe_invoice_id = stripe_invoice_id
    await db.flush()
    return True


def _charge_last_refund_id(charge: dict) -> str | None:
    refunds = charge.get("refunds")
    if isinstance(refunds, dict):
        data = refunds.get("data") or []
        if data and isinstance(data[0], dict) and data[0].get("id"):
            return str(data[0]["id"])
    if isinstance(refunds, list) and refunds:
        first = refunds[0]
        if isinstance(first, dict) and first.get("id"):
            return str(first["id"])
        if isinstance(first, str):
            return first
    rid = charge.get("refund")
    if isinstance(rid, str) and rid:
        return rid
    return None


async def mark_client_invoice_refunded(
    charge: dict, connected_account: str | None, db: AsyncSession
) -> bool:
    from src.core.models.lean_fsm import ClientInvoice

    stripe_invoice_id = charge.get("invoice")
    metadata = charge.get("metadata") or {}
    invoice_ref = metadata.get("invoice_ref") or metadata.get("client_invoice_id")
    row: ClientInvoice | None = None
    if stripe_invoice_id:
        row = (
            await db.execute(
                select(ClientInvoice).where(ClientInvoice.stripe_invoice_id == stripe_invoice_id)
            )
        ).scalar_one_or_none()
    if row is None and invoice_ref:
        try:
            row = (
                await db.execute(
                    select(ClientInvoice).where(ClientInvoice.id == uuid.UUID(str(invoice_ref)))
                )
            ).scalar_one_or_none()
        except (ValueError, AttributeError):
            row = None
    if row is None:
        logger.info(
            "billing.webhook.client_invoice_refund_unmatched stripe_invoice=%s ref=%s acct=%s obj=%s",
            stripe_invoice_id,
            invoice_ref,
            connected_account,
            charge.get("id"),
        )
        return False
    org_account = await _org_connected_account_id(db, row.org_id)
    if not _callback_targets_row(
        row_org_id=row.org_id,
        row_id=row.id,
        row_account_id=row.connected_account_id,
        row_stripe_invoice_id=row.stripe_invoice_id,
        event_stripe_invoice_id=stripe_invoice_id,
        org_connected_account=org_account,
        metadata=metadata,
        connected_account=connected_account,
    ):
        logger.warning(
            "billing.webhook.client_invoice_refund_mismatch stripe_invoice=%s ref=%s acct=%s obj=%s",
            stripe_invoice_id,
            invoice_ref,
            connected_account,
            charge.get("id"),
        )
        return False
    org_id = row.org_id
    if charge.get("amount_refunded") is not None:
        amount = int(charge["amount_refunded"])
    else:
        amount = int(charge.get("amount") or 0)
    refund_id = _charge_last_refund_id(charge)
    values: dict[str, Any] = {"refunded_amount_cents": amount, "last_stripe_refund_id": refund_id}
    if row.refunded_at is None:
        values["refunded_at"] = datetime.now(UTC)
    await db.execute(
        update(ClientInvoice)
        .where(ClientInvoice.org_id == org_id, ClientInvoice.id == row.id)
        .values(**values)
    )
    obj_id = charge.get("id") or ""
    provider_id = f"stripe_charge:{obj_id}"
    body = f"Refund: ${amount / 100:.2f}"
    meta = {
        "event_type": "charge.refunded",
        "stripe_object_id": obj_id,
        "stripe_customer_id": charge.get("customer"),
        "charge_id": obj_id,
        "payment_intent": charge.get("payment_intent"),
        "status": charge.get("status"),
        "amount": amount,
        "currency": charge.get("currency"),
        "client_invoice_id": str(row.id),
        "connected_account": connected_account,
    }
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_refund",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )
    await db.flush()
    return True


async def _match_refund_lead_charge(
    obj: dict, org_id: uuid.UUID, db: AsyncSession
) -> LeadCharge | None:
    lead_charge_ref = (obj.get("metadata") or {}).get("lead_charge_id")
    if not lead_charge_ref:
        return None
    try:
        return (
            await db.execute(
                select(LeadCharge).where(
                    LeadCharge.id == uuid.UUID(lead_charge_ref), LeadCharge.org_id == org_id
                )
            )
        ).scalar_one_or_none()
    except (ValueError, AttributeError):
        return None


async def apply_refund_event(event_type: str, obj: dict, db: AsyncSession) -> bool:
    org_id = await lifecycle_org_id(obj, db)
    if org_id is None:
        logger.info(
            "billing.webhook.refund_unresolved_org type=%s customer=%s obj=%s",
            event_type,
            obj.get("customer"),
            obj.get("id"),
        )
        return False
    obj_id = obj.get("id") or ""
    is_refund_object = event_type == "refund.updated"
    provider_id = f"stripe_refund:{obj_id}" if is_refund_object else f"stripe_charge:{obj_id}"
    amount = (
        obj.get("amount") if is_refund_object else obj.get("amount_refunded") or obj.get("amount")
    )
    body = f"Refund: ${int(amount or 0) / 100:.2f}"
    meta = {
        "event_type": event_type,
        "stripe_object_id": obj_id,
        "stripe_customer_id": obj.get("customer"),
        "charge_id": obj.get("charge") or (None if is_refund_object else obj_id),
        "payment_intent": obj.get("payment_intent"),
        "status": obj.get("status"),
        "amount": int(amount or 0),
        "currency": obj.get("currency"),
    }
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_refund",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )
    charge = await _match_refund_lead_charge(obj, org_id, db)
    if charge is None:
        logger.info(
            "billing.webhook.refund_lead_charge_unmatched type=%s obj=%s", event_type, obj_id
        )
        return True
    if charge.status == "refunded":
        return True
    if charge.status != "charged":
        return True
    charge.status = "refunded"
    await db.flush()
    return True


async def lifecycle_org_id(obj: dict, db: AsyncSession) -> uuid.UUID | None:
    metadata = obj.get("metadata") or {}
    org_meta = metadata.get("org_id")
    if org_meta and org_meta != "synthetic":
        try:
            return uuid.UUID(org_meta)
        except (ValueError, AttributeError):
            pass
    return await resolve_org_id(obj.get("customer"), db)


async def ensure_profile_customer(
    db: AsyncSession, org_id: uuid.UUID, customer_id: str | None
) -> None:
    if not customer_id:
        return
    profile = (
        await db.execute(select(BillingProfile).where(BillingProfile.org_id == org_id))
    ).scalar_one_or_none()
    if profile is not None and (not profile.stripe_customer_id):
        profile.stripe_customer_id = customer_id


async def apply_invoice_lifecycle(event_type: str, invoice: dict, db: AsyncSession) -> bool:
    from src.services import billing_lifecycle as lc

    org_id = await lifecycle_org_id(invoice, db)
    if org_id is None:
        logger.info(
            "billing.lifecycle.unresolved_org type=%s customer=%s invoice=%s",
            event_type,
            invoice.get("customer"),
            invoice.get("id"),
        )
        return False
    if event_type == "invoice.payment_succeeded":
        sub_id = invoice.get("subscription")
        changed = await lc.apply_subscription_active(
            db, org_id=org_id, subscription_id=sub_id, source=event_type
        )
        if changed:
            await ensure_profile_customer(db, org_id, invoice.get("customer"))
        return changed
    changed = await lc.apply_payment_failed(db, org_id=org_id, source=event_type)
    return changed


async def apply_subscription_lifecycle(event_type: str, sub: dict, db: AsyncSession) -> bool:
    from src.services import billing_lifecycle as lc

    org_id = await lifecycle_org_id(sub, db)
    if org_id is None:
        logger.info(
            "billing.lifecycle.unresolved_org type=%s customer=%s sub=%s",
            event_type,
            sub.get("customer"),
            sub.get("id"),
        )
        return False
    if event_type == "customer.subscription.deleted":
        return await lc.apply_subscription_canceled(db, org_id=org_id, source=event_type)
    stripe_status = (sub.get("status") or "").lower()
    if stripe_status not in ("active", "trialing"):
        logger.info(
            "billing.lifecycle.sub_updated_noop org=%s stripe_status=%s", org_id, stripe_status
        )
        return False
    if stripe_status == "trialing":
        return False
    changed = await lc.apply_subscription_active(
        db, org_id=org_id, subscription_id=sub.get("id"), source=event_type
    )
    if changed:
        await ensure_profile_customer(db, org_id, sub.get("customer"))
    return changed


DISPUTE_EVENT_TYPES = ("charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed")


async def dispute_org_id(dispute: dict, db: AsyncSession) -> uuid.UUID | None:
    customer = dispute.get("customer")
    if customer:
        return await resolve_org_id(customer, db)
    charge_id = dispute.get("charge")
    if not charge_id:
        return None
    configure_stripe_client()
    try:
        charge = stripe.Charge.retrieve(charge_id)
        customer = (
            charge.get("customer")
            if isinstance(charge, dict)
            else getattr(charge, "customer", None)
        )
    except Exception:
        logger.warning("billing.dispute.charge_lookup_failed charge=%s", charge_id)
        return None
    return await resolve_org_id(customer, db)


async def write_dispute_activity(
    event_type: str, dispute: dict, org_id: uuid.UUID, db: AsyncSession
) -> None:
    dispute_id = dispute.get("id") or ""
    provider_id = f"stripe_dispute:{dispute_id}"
    amount_cents = int(dispute.get("amount") or 0)
    due_raw = (dispute.get("evidence_details") or {}).get("evidence_due_by")
    due_iso = datetime.fromtimestamp(int(due_raw), tz=UTC).isoformat() if due_raw else None
    status = dispute.get("status")
    phase = event_type.split(".")[-1]
    due_note = f" - evidence due {due_iso[:10]}" if due_iso else ""
    if phase == "created":
        body = f"Dispute opened: ${amount_cents / 100:.2f}{due_note}"
    elif phase == "updated":
        body = f"Dispute update: ${amount_cents / 100:.2f}{due_note}"
    else:
        body = f"Dispute {status or 'closed'}: ${amount_cents / 100:.2f}"
    meta: dict[str, Any] = {
        "stripe_dispute_id": dispute_id,
        "stripe_charge_id": dispute.get("charge"),
        "event_type": event_type,
        "phase": phase,
        "status": status,
        "amount_cents": amount_cents,
        "currency": dispute.get("currency"),
        "evidence_due_by": due_iso,
    }
    if phase == "closed":
        meta["outcome"] = status
    existing = (
        await db.execute(select(Activity).where(Activity.provider_message_id == provider_id))
    ).scalar_one_or_none()
    if existing:
        existing.body = body
        existing.meta = meta
    else:
        db.add(
            Activity(
                org_id=org_id,
                kind="billing_dispute",
                body=body,
                meta=meta,
                actor="system",
                provider_message_id=provider_id,
            )
        )


async def apply_dispute_lifecycle(event_type: str, dispute: dict, db: AsyncSession) -> bool:
    from src.services import billing_lifecycle as lc

    org_id = await dispute_org_id(dispute, db)
    if org_id is None:
        logger.info(
            "billing.lifecycle.unresolved_org type=%s charge=%s dispute=%s",
            event_type,
            dispute.get("charge"),
            dispute.get("id"),
        )
        return False
    await write_dispute_activity(event_type, dispute, org_id, db)
    phase = event_type.split(".")[-1]
    if phase == "created":
        await lc.apply_payment_failed(db, org_id=org_id, source=event_type)
    return True


class BillingHooks:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def dispatch(
        self,
        event_type: str,
        obj: dict,
        connected_account: str | None,
        *,
        event_id: str | None = None,
        provider: str = "stripe",
    ) -> None:
        claimed = await _claim_billing_event(
            self.db,
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            obj=obj,
            connected_account=connected_account,
        )
        if not claimed:
            logger.info(
                "billing.webhook.duplicate_suppressed provider=%s event=%s type=%s",
                provider,
                event_id,
                event_type,
            )
            return
        await self._dispatch_branches(event_type, obj, connected_account)

    async def _dispatch_branches(
        self, event_type: str, obj: dict, connected_account: str | None
    ) -> None:
        disposition = EVENT_DISPOSITIONS.get(event_type)
        if disposition is not None:
            logger.info(
                "billing.webhook.acknowledged type=%s disposition=%s", event_type, disposition
            )
        if event_type in ("invoice.finalized", "invoice.paid"):
            await write_invoice_activity(event_type, obj, self.db)
            if event_type == "invoice.paid":
                await mark_client_invoice_paid(obj, connected_account, self.db)
                await bridge_payment_to_won(event_type, obj, self.db)
        elif event_type in ("invoice.payment_succeeded", "invoice.payment_failed"):
            if not connected_account:
                await apply_invoice_lifecycle(event_type, obj, self.db)
        elif event_type in DISPUTE_EVENT_TYPES:
            if not connected_account:
                await apply_dispute_lifecycle(event_type, obj, self.db)
        elif event_type in (
            "customer.subscription.updated",
            "customer.subscription.deleted",
            "customer.subscription.created",
        ):
            if event_type == "customer.subscription.created" and disposition != "handled_here":
                return
            if not connected_account:
                await apply_subscription_lifecycle(event_type, obj, self.db)
        elif event_type in ("charge.refunded", "refund.updated"):
            if not connected_account:
                await apply_refund_event(event_type, obj, self.db)
            elif event_type == "charge.refunded":
                await mark_client_invoice_refunded(obj, connected_account, self.db)
        elif event_type in ("payment_intent.succeeded", "setup_intent.succeeded"):
            await write_checkout_reconcile_activity(event_type, obj, self.db)
            if event_type == "payment_intent.succeeded":
                await bridge_payment_to_won(event_type, obj, self.db)
        elif event_type in ("payment_intent.payment_failed", "charge.failed"):
            if event_type in ENDPOINT_SUBSCRIBED_EVENTS:
                await apply_failed_charge_lifecycle(event_type, obj, self.db)
        elif disposition is not None:
            return
        else:
            logger.info("billing.webhook.unhandled type=%s", event_type)


async def _claim_billing_event(
    db: AsyncSession,
    *,
    provider: str,
    event_id: str | None,
    event_type: str,
    obj: dict,
    connected_account: str | None,
) -> bool:
    if not event_id:
        logger.warning("billing.webhook.gate.no_event_id type=%s", event_type)
        return True
    from src.core.models.billing import (
        WEBHOOK_EVENT_APPLIED,
        WEBHOOK_EVENT_UNRESOLVED,
        BillingWebhookEvent,
    )

    try:
        org_id = await lifecycle_org_id(obj, db)
    except Exception:
        org_id = None
    stmt = (
        pg_insert(BillingWebhookEvent.__table__)
        .values(
            provider=provider,
            stripe_event_id=event_id,
            event_type=event_type,
            org_id=org_id,
            payload=obj,
            connected_account=connected_account,
            resolution_status=WEBHOOK_EVENT_APPLIED
            if org_id is not None
            else WEBHOOK_EVENT_UNRESOLVED,
        )
        .on_conflict_do_nothing(index_elements=["provider", "stripe_event_id"])
        .returning(BillingWebhookEvent.id)
    )
    try:
        async with db.begin_nested():
            result = await db.execute(stmt)
    except (ProgrammingError, OperationalError):
        logger.warning("billing.webhook.gate.ledger_unavailable type=%s", event_type)
        return True
    return result.scalar() is not None


async def list_unresolved_webhook_events(db: AsyncSession, limit: int = 50) -> list[dict[str, Any]]:
    from src.core.models.billing import WEBHOOK_EVENT_UNRESOLVED, BillingWebhookEvent

    rows = (
        (
            await db.execute(
                select(BillingWebhookEvent)
                .where(BillingWebhookEvent.resolution_status == WEBHOOK_EVENT_UNRESOLVED)
                .order_by(BillingWebhookEvent.received_at.asc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "provider": row.provider,
            "stripe_event_id": row.stripe_event_id,
            "event_type": row.event_type,
            "received_at": row.received_at.isoformat() if row.received_at else None,
        }
        for row in rows
    ]


async def reprocess_unresolved_webhook_events(
    db: AsyncSession, limit: int = 50
) -> dict[str, list[str]]:
    from src.core.models.billing import (
        WEBHOOK_EVENT_APPLIED,
        WEBHOOK_EVENT_UNRESOLVED,
        BillingWebhookEvent,
    )

    rows = (
        (
            await db.execute(
                select(BillingWebhookEvent)
                .where(BillingWebhookEvent.resolution_status == WEBHOOK_EVENT_UNRESOLVED)
                .order_by(BillingWebhookEvent.received_at.asc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    hooks = BillingHooks(db)
    handled: list[str] = []
    for row in rows:
        payload = row.payload or {}
        try:
            org_id = await lifecycle_org_id(payload, db)
        except Exception:
            org_id = None
        if org_id is None:
            continue
        row.org_id = org_id
        row.resolution_status = WEBHOOK_EVENT_APPLIED
        await hooks._dispatch_branches(row.event_type or "", payload, row.connected_account)
        handled.append(row.stripe_event_id)
    return {"handled": handled}
