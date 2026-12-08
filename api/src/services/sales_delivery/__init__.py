from __future__ import annotations
from src.core.scope import Scope
from src.services.sales_delivery._costing import CostingWorkflows
from src.services.sales_delivery._invoices import InvoiceWorkflows
from src.services.sales_delivery._jobs import JobWorkflows
from src.services.sales_delivery._price_book import PriceBookWorkflows
from src.services.sales_delivery._properties import PropertyWorkflows
from src.services.sales_delivery._quotes import QuoteWorkflows

__all__ = ("properties", "price_book", "quotes", "jobs", "invoices", "costing")


def properties(scope: Scope) -> PropertyWorkflows:
    return PropertyWorkflows(scope)


def price_book(scope: Scope) -> PriceBookWorkflows:
    return PriceBookWorkflows(scope)


def quotes(scope: Scope) -> QuoteWorkflows:
    return QuoteWorkflows(scope)


def jobs(scope: Scope) -> JobWorkflows:
    return JobWorkflows(scope)


def invoices(scope: Scope) -> InvoiceWorkflows:
    return InvoiceWorkflows(scope)


def costing(scope: Scope) -> CostingWorkflows:
    return CostingWorkflows(scope)
