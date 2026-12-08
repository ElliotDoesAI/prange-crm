import uuid
from datetime import datetime
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

CALENDAR_TYPES = ("round_robin", "collective", "class", "personal", "event", "service_menu")
BOOKING_STATUSES = ("confirmed", "rescheduled", "cancelled", "no_show", "showed")
BOOKING_SOURCES = ("api", "public", "agent", "import")


class Calendar(Base):
    __tablename__ = "calendars"
    __table_args__ = (
        Index("ix_crm_calendars_org", "org_id"),
        UniqueConstraint("org_id", "slug", name="uq_crm_calendars_org_slug"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    calendar_type: Mapped[str] = mapped_column(String(20), nullable=False, default="round_robin")
    rr_strategy: Mapped[str] = mapped_column(String(24), nullable=False, default="availability")
    auto_confirm: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    widget_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    confirmation_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class EventType(Base):
    __tablename__ = "event_types"
    __table_args__ = (
        Index("ix_crm_event_types_cal", "calendar_id"),
        UniqueConstraint("org_id", "slug", name="uq_crm_event_types_org_slug"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.calendars.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    slot_interval_min: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    pre_buffer_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    post_buffer_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_notice_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    booking_range_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    per_slot_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    per_day_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    location_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    form_fields: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    allow_reschedule: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_cancel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CalendarMember(Base):
    __tablename__ = "calendar_members"
    __table_args__ = (
        UniqueConstraint("calendar_id", "member_user_id", name="uq_crm_calmember_cal_user"),
        Index("ix_crm_calmember_cal", "calendar_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.calendars.id", ondelete="CASCADE"), nullable=False
    )
    member_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    priority: Mapped[float] = mapped_column(Numeric(2, 1), nullable=False, default=0.5)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    sync_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AvailabilitySchedule(Base):
    __tablename__ = "availability_schedules"
    __table_args__ = (
        Index("ix_crm_avail_cal", "calendar_id"),
        Index("ix_crm_avail_cal_member", "calendar_id", "member_user_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.calendars.id", ondelete="CASCADE"), nullable=False
    )
    member_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    weekly: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    overrides: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("ix_crm_bookings_org_start", "org_id", "start_utc"),
        Index("ix_crm_bookings_cal_start", "calendar_id", "start_utc"),
        Index("ix_crm_bookings_member_start", "assigned_member_user_id", "start_utc"),
        Index("ix_crm_bookings_contact", "contact_id"),
        UniqueConstraint("reschedule_token", name="uq_crm_bookings_resched_tok"),
        UniqueConstraint("cancel_token", name="uq_crm_bookings_cancel_tok"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.calendars.id", ondelete="CASCADE"), nullable=False
    )
    event_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.event_types.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.contacts.id", ondelete="SET NULL"), nullable=True
    )
    assigned_member_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="Appointment")
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")
    showed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    no_show_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="api")
    reschedule_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancel_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    activity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.activities.id", ondelete="SET NULL"), nullable=True
    )
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CalendarResource(Base):
    __tablename__ = "calendar_resources"
    __table_args__ = (
        Index("ix_crm_calendar_resources_org", "org_id"),
        Index("ix_crm_calendar_resources_cal", "calendar_id"),
        UniqueConstraint("org_id", "key", name="uq_crm_calendar_resources_org_key"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.calendars.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class EventTypeResource(Base):
    __tablename__ = "event_type_resources"
    __table_args__ = (
        Index("ix_crm_event_type_resources_et", "event_type_id"),
        Index("ix_crm_event_type_resources_res", "calendar_resource_id"),
        UniqueConstraint(
            "event_type_id", "calendar_resource_id", name="uq_crm_event_type_resource"
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.event_types.id", ondelete="CASCADE"), nullable=False
    )
    calendar_resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.calendar_resources.id", ondelete="CASCADE"),
        nullable=False,
    )
    quantity_required: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class ResourceBooking(Base):
    __tablename__ = "resource_bookings"
    __table_args__ = (
        Index("ix_crm_resource_bookings_booking", "booking_id"),
        Index("ix_crm_resource_bookings_res", "calendar_resource_id"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.bookings.id", ondelete="CASCADE"), nullable=False
    )
    calendar_resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.calendar_resources.id", ondelete="CASCADE"),
        nullable=False,
    )
