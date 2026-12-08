from __future__ import annotations
from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.decision_support import geo as geo_app
from src.services.geo.checklist import GEO_CHECKLIST

router = APIRouter(tags=["geo"])


class ConfigBody(BaseModel):
    brand: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    niche: str = "field service"
    state: str = ""
    domain: str = ""
    cities: list[str] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    max_city_prompts: int = Field(default=6, ge=1, le=40)
    max_service_city_prompts: int = Field(default=12, ge=1, le=60)


class ConfigOut(BaseModel):
    id: str
    brand: str
    aliases: list[str]
    niche: str
    state: str
    domain: str
    cities: list[str]
    services: list[str]
    competitors: list[str]
    max_city_prompts: int
    max_service_city_prompts: int
    status: str


class CaptureRecord(BaseModel):
    engine: str
    query: str
    answer: str = ""
    links: list[str] = Field(default_factory=list)


class RunBody(BaseModel):
    engines: list[str] = Field(default_factory=lambda: ["tavily"])
    captures: list[CaptureRecord] = Field(default_factory=list)


class SeedFromGbpBody(BaseModel):
    location_name: str | None = None
    brand_hint: str = ""
    competitors: list[str] = Field(default_factory=list)


@router.get("/geo/config", response_model=ConfigOut | None)
async def get_config(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> ConfigOut | None:
    with http_errors():
        row = await geo_app(bind_scope(db, org)).get_config()
    return ConfigOut(**row) if row else None


@router.put("/geo/config", response_model=ConfigOut)
async def put_config(
    body: ConfigBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> ConfigOut:
    with http_errors():
        row = await geo_app(bind_scope(db, org, actor_override=x_actor)).put_config(body)
    return ConfigOut(**row)


@router.post("/geo/config/seed-from-gbp", response_model=ConfigOut)
async def seed_from_gbp(
    body: SeedFromGbpBody | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> ConfigOut:
    seed = body or SeedFromGbpBody()
    with http_errors():
        row = await geo_app(bind_scope(db, org, actor_override=x_actor)).seed_from_gbp(
            location_name=seed.location_name,
            brand_hint=seed.brand_hint,
            competitors=seed.competitors,
        )
    return ConfigOut(**row)


@router.post("/geo/run")
async def run_now(
    body: RunBody | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body or RunBody()
    with http_errors():
        return await geo_app(bind_scope(db, org)).run_now(
            engines=payload.engines, captures=[row.model_dump() for row in payload.captures]
        )


@router.get("/geo/overview")
async def overview(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await geo_app(bind_scope(db, org)).overview()


@router.get("/geo/runs")
async def list_runs(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    engine: str | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=365),
) -> dict:
    with http_errors():
        return await geo_app(bind_scope(db, org)).list_runs(engine=engine, limit=limit)


@router.get("/geo/runs/{run_id}")
async def run_detail(
    run_id: str, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await geo_app(bind_scope(db, org)).run_detail(run_id)


@router.get("/geo/checklist")
async def checklist(org: OrgContext = Depends(get_current_org)) -> dict:
    return {"checklist": GEO_CHECKLIST}


enforce_module(router, "reporting")
