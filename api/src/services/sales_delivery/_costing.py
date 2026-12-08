from __future__ import annotations
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased
from src.core.models.job_costing import JobLaborEntry, JobMaterialEntry, JobPurchaseOrder
from src.core.models.lean_fsm import ClientInvoice, Job, PriceBookItem
from src.core.scope import Scope
from src.services._errors import InvalidInput, NotFound
from src.services.timeline import record


def _labor_total(minutes: int, rate_cents: int) -> int:
    return int(
        (Decimal(minutes) * Decimal(rate_cents) / 60).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


def _not_superseded(model: Any) -> Any:
    successor = aliased(model)
    return ~exists(select(successor.id).where(successor.supersedes_id == model.id))


def _margin_fields(revenue_cents: int, cost_cents: int) -> dict[str, Any]:
    margin_cents = revenue_cents - cost_cents
    if revenue_cents == 0:
        return {
            "revenue_cents": revenue_cents,
            "cost_cents": cost_cents,
            "margin_cents": margin_cents,
            "margin_bp": None,
            "margin": None,
        }
    return {
        "revenue_cents": revenue_cents,
        "cost_cents": cost_cents,
        "margin_cents": margin_cents,
        "margin_bp": round(margin_cents * 10000 / revenue_cents),
        "margin": margin_cents / revenue_cents,
    }


def _is_unique_violation(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None) or exc
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == "23505"


class CostingWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def add_labor(
        self,
        job_id: uuid.UUID,
        minutes: int,
        rate_cents: int,
        worker_user_id: uuid.UUID | None = None,
        supersedes_id: uuid.UUID | None = None,
    ) -> JobLaborEntry:
        job = await self._require_job(job_id)
        await self._require_open_head(JobLaborEntry, job_id, supersedes_id)
        entry = JobLaborEntry(
            org_id=self.scope.organization_id,
            job_id=job.id,
            worker_user_id=worker_user_id,
            minutes=minutes,
            rate_cents=rate_cents,
            total_cents=_labor_total(minutes, rate_cents),
            supersedes_id=supersedes_id,
            created_by_user_id=self.scope.user_id,
        )
        await self._insert(entry)
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=job.contact_id,
            kind="job_cost_labor_added",
            body="Labor cost recorded",
            actor=self.scope.actor,
            meta={
                "job_id": str(job.id),
                "entry_id": str(entry.id),
                "amount_cents": entry.total_cents,
            },
        )
        return entry

    async def add_material(
        self,
        job_id: uuid.UUID,
        description: str,
        qty: int,
        unit_cost_cents: int,
        price_book_item_id: uuid.UUID | None = None,
        supersedes_id: uuid.UUID | None = None,
    ) -> JobMaterialEntry:
        job = await self._require_job(job_id)
        if price_book_item_id is not None:
            await self._require_price_book_item(price_book_item_id)
        await self._require_open_head(JobMaterialEntry, job_id, supersedes_id)
        entry = JobMaterialEntry(
            org_id=self.scope.organization_id,
            job_id=job.id,
            price_book_item_id=price_book_item_id,
            description=description,
            qty=qty,
            unit_cost_cents=unit_cost_cents,
            total_cents=qty * unit_cost_cents,
            supersedes_id=supersedes_id,
            created_by_user_id=self.scope.user_id,
        )
        await self._insert(entry)
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=job.contact_id,
            kind="job_cost_material_added",
            body="Material cost recorded",
            actor=self.scope.actor,
            meta={
                "job_id": str(job.id),
                "entry_id": str(entry.id),
                "amount_cents": entry.total_cents,
            },
        )
        return entry

    async def add_purchase_order(
        self, job_id: uuid.UUID, vendor: str, amount_cents: int
    ) -> JobPurchaseOrder:
        job = await self._require_job(job_id)
        entry = JobPurchaseOrder(
            org_id=self.scope.organization_id,
            job_id=job.id,
            vendor=vendor,
            amount_cents=amount_cents,
            status="ordered",
            received_at=None,
            supersedes_id=None,
            created_by_user_id=self.scope.user_id,
        )
        await self._insert(entry)
        await self._record_po_change(job, entry)
        return entry

    async def receive_purchase_order(self, job_id: uuid.UUID, po_id: uuid.UUID) -> JobPurchaseOrder:
        job = await self._require_job(job_id)
        head = (
            await self.db.execute(
                self.scope.select(JobPurchaseOrder).where(JobPurchaseOrder.id == po_id)
            )
        ).scalar_one_or_none()
        if head is None or head.job_id != job_id:
            raise NotFound("purchase order not found")
        existing = (
            await self.db.execute(
                self.scope.select(JobPurchaseOrder).where(JobPurchaseOrder.supersedes_id == head.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise InvalidInput("row already superseded")
        if head.status != "ordered":
            raise InvalidInput("purchase order is not ordered")
        entry = JobPurchaseOrder(
            org_id=head.org_id,
            job_id=head.job_id,
            vendor=head.vendor,
            amount_cents=head.amount_cents,
            status="received",
            received_at=datetime.now(UTC),
            supersedes_id=head.id,
            created_by_user_id=self.scope.user_id,
        )
        await self._insert(entry)
        await self._record_po_change(job, entry)
        return entry

    async def void_purchase_order(self, job_id: uuid.UUID, po_id: uuid.UUID) -> JobPurchaseOrder:
        job = await self._require_job(job_id)
        head = (
            await self.db.execute(
                self.scope.select(JobPurchaseOrder).where(JobPurchaseOrder.id == po_id)
            )
        ).scalar_one_or_none()
        if head is None or head.job_id != job_id:
            raise NotFound("purchase order not found")
        existing = (
            await self.db.execute(
                self.scope.select(JobPurchaseOrder).where(JobPurchaseOrder.supersedes_id == head.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise InvalidInput("row already superseded")
        if head.status not in ("ordered", "received"):
            raise InvalidInput("purchase order cannot be voided")
        entry = JobPurchaseOrder(
            org_id=head.org_id,
            job_id=head.job_id,
            vendor=head.vendor,
            amount_cents=head.amount_cents,
            status="void",
            received_at=None,
            supersedes_id=head.id,
            created_by_user_id=self.scope.user_id,
        )
        await self._insert(entry)
        await self._record_po_change(job, entry)
        return entry

    async def list_costs(self, job_id: uuid.UUID) -> dict[str, Any]:
        await self._require_job(job_id)
        labor = list(
            (
                await self.db.execute(
                    self.scope.select(JobLaborEntry)
                    .where(JobLaborEntry.job_id == job_id)
                    .order_by(JobLaborEntry.created_at)
                )
            )
            .scalars()
            .all()
        )
        materials = list(
            (
                await self.db.execute(
                    self.scope.select(JobMaterialEntry)
                    .where(JobMaterialEntry.job_id == job_id)
                    .order_by(JobMaterialEntry.created_at)
                )
            )
            .scalars()
            .all()
        )
        purchase_orders = list(
            (
                await self.db.execute(
                    self.scope.select(JobPurchaseOrder)
                    .where(JobPurchaseOrder.job_id == job_id)
                    .order_by(JobPurchaseOrder.created_at)
                )
            )
            .scalars()
            .all()
        )
        return {
            "labor": labor,
            "materials": materials,
            "purchase_orders": purchase_orders,
            "cost_cents": await self._cost_cents(job_id),
        }

    async def margin(self, job_id: uuid.UUID) -> dict[str, Any]:
        await self._require_job(job_id)
        revenue_cents = await self._revenue_cents(job_id)
        cost_cents = await self._cost_cents(job_id)
        return _margin_fields(revenue_cents, cost_cents)

    async def _require_job(self, job_id: uuid.UUID) -> Job:
        job = (
            await self.db.execute(self.scope.select(Job).where(Job.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            raise NotFound("job not found")
        return job

    async def _require_price_book_item(self, item_id: uuid.UUID) -> PriceBookItem:
        item = (
            await self.db.execute(
                self.scope.select(PriceBookItem).where(PriceBookItem.id == item_id)
            )
        ).scalar_one_or_none()
        if item is None:
            raise NotFound("price book item not found")
        return item

    async def _require_open_head(
        self, model: Any, job_id: uuid.UUID, supersedes_id: uuid.UUID | None
    ) -> Any | None:
        if supersedes_id is None:
            return None
        target = (
            await self.db.execute(self.scope.select(model).where(model.id == supersedes_id))
        ).scalar_one_or_none()
        if target is None or target.job_id != job_id:
            raise InvalidInput("cannot supersede a row on a different job")
        successor = (
            await self.db.execute(
                self.scope.select(model).where(model.supersedes_id == supersedes_id)
            )
        ).scalar_one_or_none()
        if successor is not None:
            raise InvalidInput("row already superseded")
        return target

    async def _insert(self, row: Any) -> Any:
        self.db.add(row)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            if _is_unique_violation(exc):
                raise InvalidInput("row already superseded") from exc
            raise
        await self.db.refresh(row)
        return row

    async def _record_po_change(self, job: Job, entry: JobPurchaseOrder) -> None:
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=job.contact_id,
            kind="job_cost_po_changed",
            body=f"Purchase order {entry.status}",
            actor=self.scope.actor,
            meta={
                "job_id": str(job.id),
                "entry_id": str(entry.id),
                "amount_cents": entry.amount_cents,
                "status": entry.status,
            },
        )

    async def _revenue_cents(self, job_id: uuid.UUID) -> int:
        invoices = (
            (
                await self.db.execute(
                    self.scope.select(ClientInvoice)
                    .where(ClientInvoice.job_id == job_id)
                    .where(ClientInvoice.status.in_(("sent", "paid")))
                )
            )
            .scalars()
            .all()
        )
        return sum((inv.total_cents - inv.refunded_amount_cents for inv in invoices))

    async def _cost_cents(self, job_id: uuid.UUID) -> int:
        labor = (
            (
                await self.db.execute(
                    self.scope.select(JobLaborEntry)
                    .where(JobLaborEntry.job_id == job_id)
                    .where(_not_superseded(JobLaborEntry))
                )
            )
            .scalars()
            .all()
        )
        materials = (
            (
                await self.db.execute(
                    self.scope.select(JobMaterialEntry)
                    .where(JobMaterialEntry.job_id == job_id)
                    .where(_not_superseded(JobMaterialEntry))
                )
            )
            .scalars()
            .all()
        )
        purchase_orders = (
            (
                await self.db.execute(
                    self.scope.select(JobPurchaseOrder)
                    .where(JobPurchaseOrder.job_id == job_id)
                    .where(JobPurchaseOrder.status == "received")
                    .where(_not_superseded(JobPurchaseOrder))
                )
            )
            .scalars()
            .all()
        )
        return (
            sum((row.total_cents for row in labor))
            + sum((row.total_cents for row in materials))
            + sum((row.amount_cents for row in purchase_orders))
        )
