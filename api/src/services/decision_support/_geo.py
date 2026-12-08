from __future__ import annotations
from typing import Any
from sqlalchemy import select
from src.core.models.geo import (
    GbpLocationOwnership,
    GeoQueryResult,
    GeoTrackedPrompt,
    GeoVisibilityRun,
)
from src.core.scope import Scope
from src.services._errors import Forbidden, NotFound, ServiceUnavailable
from src.services.geo import run_geo_visibility
from src.services.geo.gbp_seed import (
    GbpSeedError,
    canonical_location_resource_name,
    params_from_gbp,
)

GEO_LOCATION_NOT_VERIFIED = "geo location is not verified for this organization"


class GeoWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def config_view(self, row: GeoTrackedPrompt) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "brand": row.brand,
            "aliases": list(row.aliases or []),
            "niche": row.niche,
            "state": row.state,
            "domain": row.domain,
            "cities": list(row.cities or []),
            "services": list(row.services or []),
            "competitors": list(row.competitors or []),
            "max_city_prompts": row.max_city_prompts,
            "max_service_city_prompts": row.max_service_city_prompts,
            "status": row.status,
        }

    async def _active_config(self) -> GeoTrackedPrompt | None:
        return (
            await self.db.execute(
                select(GeoTrackedPrompt).where(
                    GeoTrackedPrompt.org_id == self.scope.organization_id,
                    GeoTrackedPrompt.status == "active",
                )
            )
        ).scalar_one_or_none()

    async def get_config(self) -> dict[str, Any] | None:
        row = await self._active_config()
        return self.config_view(row) if row else None

    async def put_config(self, body: Any) -> dict[str, Any]:
        row = await self._active_config()
        if row is None:
            row = GeoTrackedPrompt(
                org_id=self.scope.organization_id, brand=body.brand, created_by=self.scope.actor
            )
            self.db.add(row)
        row.brand = body.brand
        row.aliases = list(body.aliases)
        row.niche = body.niche or "field service"
        row.state = body.state
        row.domain = body.domain
        row.cities = list(body.cities)
        row.services = list(body.services)
        row.competitors = list(body.competitors)
        row.max_city_prompts = body.max_city_prompts
        row.max_service_city_prompts = body.max_service_city_prompts
        row.updated_by = self.scope.actor
        await self.db.flush()
        await self.db.refresh(row)
        return self.config_view(row)

    async def seed_from_gbp(
        self, *, location_name: str | None, brand_hint: str, competitors: list[str]
    ) -> dict[str, Any]:
        candidate = None
        if location_name:
            try:
                candidate = canonical_location_resource_name(location_name)
            except GbpSeedError:
                raise Forbidden(GEO_LOCATION_NOT_VERIFIED) from None
        stmt = select(GbpLocationOwnership.location_resource_name).where(
            GbpLocationOwnership.org_id == self.scope.organization_id,
            GbpLocationOwnership.status == "verified",
        )
        if candidate:
            stmt = stmt.where(GbpLocationOwnership.location_resource_name == candidate)
        authorized = list((await self.db.execute(stmt)).scalars().all())
        if not authorized:
            raise Forbidden(GEO_LOCATION_NOT_VERIFIED)
        try:
            params, _place_id = await params_from_gbp(
                location_name=candidate, brand_hint=brand_hint, authorized=authorized
            )
        except GbpSeedError as exc:
            raise ServiceUnavailable(f"GBP auto-seed unavailable: {exc}") from exc
        row = await self._active_config()
        if row is None:
            row = GeoTrackedPrompt(
                org_id=self.scope.organization_id, brand=params.brand, created_by=self.scope.actor
            )
            self.db.add(row)
        row.brand = params.brand
        row.aliases = list(params.aliases)
        row.niche = params.niche or "local services"
        row.state = params.state
        row.domain = params.domain
        row.cities = list(params.cities)
        row.services = list(params.services)
        row.competitors = list(competitors) if competitors else list(row.competitors or [])
        row.updated_by = self.scope.actor
        await self.db.flush()
        await self.db.refresh(row)
        return self.config_view(row)

    async def run_now(
        self, *, engines: list[str], captures: list[dict[str, Any]]
    ) -> dict[str, Any]:
        from src.services._errors import Conflict

        result = await run_geo_visibility(
            self.db, self.scope.organization_id, engines=engines, captures=captures
        )
        if not result["ran"] and result.get("reason") == "no_active_tracked_prompts":
            raise Conflict("No GEO config set - PUT /geo/config first")
        return result

    async def overview(self) -> dict[str, Any]:
        rows = (
            (
                await self.db.execute(
                    select(GeoVisibilityRun)
                    .where(GeoVisibilityRun.org_id == self.scope.organization_id)
                    .order_by(GeoVisibilityRun.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        latest: dict[str, GeoVisibilityRun] = {}
        for row in rows:
            latest.setdefault(row.engine, row)
        engines = [
            {
                "engine": row.engine,
                "queries": row.queries,
                "presence_rate": row.presence_rate,
                "avg_sov": row.avg_sov,
                "citation_rate": row.citation_rate,
                "avg_position": row.avg_position,
                "top_competitors": row.top_competitors,
                "as_of": row.created_at.isoformat(),
            }
            for row in latest.values()
        ]
        return {"engines": engines}

    async def list_runs(self, *, engine: str | None, limit: int) -> dict[str, Any]:
        stmt = (
            select(GeoVisibilityRun)
            .where(GeoVisibilityRun.org_id == self.scope.organization_id)
            .order_by(GeoVisibilityRun.created_at.desc())
            .limit(limit)
        )
        if engine:
            stmt = stmt.where(GeoVisibilityRun.engine == engine.strip().lower())
        rows = (await self.db.execute(stmt)).scalars().all()
        return {
            "runs": [
                {
                    "id": str(row.id),
                    "engine": row.engine,
                    "queries": row.queries,
                    "presence_rate": row.presence_rate,
                    "avg_sov": row.avg_sov,
                    "citation_rate": row.citation_rate,
                    "avg_position": row.avg_position,
                    "top_competitors": row.top_competitors,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]
        }

    async def run_detail(self, run_id: str) -> dict[str, Any]:
        run = (
            await self.db.execute(
                select(GeoVisibilityRun).where(
                    GeoVisibilityRun.id == run_id,
                    GeoVisibilityRun.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if not run:
            raise NotFound("run not found")
        results = (
            (
                await self.db.execute(
                    select(GeoQueryResult)
                    .where(GeoQueryResult.run_id == run.id)
                    .order_by(GeoQueryResult.kind, GeoQueryResult.query)
                )
            )
            .scalars()
            .all()
        )
        return {
            "run": {
                "id": str(run.id),
                "engine": run.engine,
                "queries": run.queries,
                "presence_rate": run.presence_rate,
                "avg_sov": run.avg_sov,
                "citation_rate": run.citation_rate,
                "avg_position": run.avg_position,
                "top_competitors": run.top_competitors,
                "created_at": run.created_at.isoformat(),
            },
            "results": [
                {
                    "query": row.query,
                    "city": row.city,
                    "service": row.service,
                    "kind": row.kind,
                    "brand_appeared": row.brand_appeared,
                    "position": row.position,
                    "citation_present": row.citation_present,
                    "sov": row.sov,
                    "competitors_named": row.competitors_named,
                }
                for row in results
            ],
        }
