from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.scheduling._bookings import BookingWorkflows
from src.services.scheduling._catalog import CatalogWorkflows
from src.services.scheduling._connect import ConnectWorkflows, complete_oauth
from src.services.scheduling._engine import engine_for_org
from src.services.scheduling._fallback import (
    AppointmentRow,
    calcom_book,
    calcom_slots,
    ingest_calcom_webhook,
    list_appointments,
)
from src.services.scheduling._internal import InternalScheduling
from src.services.scheduling._public import PublicScheduling
from src.services.scheduling._slot_engine import (
    DateOverride,
    EventTypeSpec,
    MemberAvailability,
    ResourceAvailability,
    Window,
    compute_slots,
    resource_free,
    select_round_robin,
    to_days,
    to_minutes,
)

scheduling_engine_for_org = engine_for_org
__all__ = (
    "catalog",
    "bookings",
    "public",
    "internal",
    "connect",
    "complete_oauth",
    "engine_for_org",
    "scheduling_engine_for_org",
    "calcom_book",
    "calcom_slots",
    "ingest_calcom_webhook",
    "list_appointments",
    "compute_slots",
    "resource_free",
    "select_round_robin",
    "to_days",
    "to_minutes",
    "AppointmentRow",
    "DateOverride",
    "EventTypeSpec",
    "MemberAvailability",
    "ResourceAvailability",
    "Window",
)


def catalog(scope: Scope) -> CatalogWorkflows:
    return CatalogWorkflows(scope)


def bookings(scope: Scope) -> BookingWorkflows:
    return BookingWorkflows(scope)


def public(db: AsyncSession) -> PublicScheduling:
    return PublicScheduling(db)


def internal(db: AsyncSession) -> InternalScheduling:
    return InternalScheduling(db)


def connect(scope: Scope) -> ConnectWorkflows:
    return ConnectWorkflows(scope)
