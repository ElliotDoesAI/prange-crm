import uuid
from datetime import datetime
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from src.core.models.base import Base

GEO_ENGINES = ["tavily", "chatgpt", "perplexity", "gemini", "ai_overviews", "copilot"]
GEO_PROMPT_STATUSES = ["active", "paused"]
GBP_LOCATION_STATUSES = ("pending", "verified", "revoked")


class GeoTrackedPrompt(Base):
    __tablename__ = "geo_tracked_prompts"
    __table_args__ = (
        Index(
            "ux_geo_prompts_org", "org_id", unique=True, postgresql_where=text("status = 'active'")
        ),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand: Mapped[str] = mapped_column(Text, nullable=False)
    aliases: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    niche: Mapped[str] = mapped_column(Text, nullable=False, default="field service")
    state: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    domain: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cities: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    services: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    competitors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    max_city_prompts: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    max_service_city_prompts: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class GeoVisibilityRun(Base):
    __tablename__ = "geo_visibility_runs"
    __table_args__ = (
        Index("ix_geo_runs_org_engine_time", "org_id", "engine", "created_at"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    engine: Mapped[str] = mapped_column(String(32), nullable=False)
    queries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    presence_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_sov: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    citation_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_position: Mapped[float | None] = mapped_column(Float, nullable=True)
    top_competitors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GeoQueryResult(Base):
    __tablename__ = "geo_query_results"
    __table_args__ = (
        Index("ix_geo_qres_run", "run_id"),
        Index("ix_geo_qres_org_time", "org_id", "created_at"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.geo_visibility_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.organizations.id", ondelete="CASCADE"), nullable=False
    )
    engine: Mapped[str] = mapped_column(String(32), nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(Text, nullable=False, default="")
    service: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    brand_appeared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    citation_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sov: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    competitors_named: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    answer_chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GbpLocationOwnership(Base):
    __tablename__ = "gbp_location_ownership"
    __table_args__ = (
        Index("uq_crm_gbp_location_ownership_resource", "location_resource_name", unique=True),
        Index("ix_crm_gbp_location_ownership_org", "org_id", "status"),
        {"schema": "crm"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    location_resource_name: Mapped[str] = mapped_column(Text, nullable=False)
    place_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    verification_method: Mapped[str] = mapped_column(String(32), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
