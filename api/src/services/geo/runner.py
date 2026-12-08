from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.geo import GeoQueryResult, GeoTrackedPrompt, GeoVisibilityRun
from src.services.geo.engine import GeoEngineError, parse_captures, tavily_answer
from src.services.geo.scorer import ClientParams, build_prompts, score_answer, summarize

logger = logging.getLogger(__name__)


def _params_from_config(cfg: GeoTrackedPrompt) -> ClientParams:
    return ClientParams(
        brand=cfg.brand,
        niche=cfg.niche or "field service",
        state=cfg.state or "",
        domain=cfg.domain or "",
        aliases=list(cfg.aliases or []),
        cities=list(cfg.cities or []),
        services=list(cfg.services or []),
        competitors=list(cfg.competitors or []),
        max_city_prompts=cfg.max_city_prompts,
        max_service_city_prompts=cfg.max_service_city_prompts,
    )


async def run_geo_visibility(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    engines: list[str] | None = None,
    captures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    cfg = (
        await db.execute(
            select(GeoTrackedPrompt).where(
                GeoTrackedPrompt.org_id == org_id, GeoTrackedPrompt.status == "active"
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        return {"ran": False, "reason": "no_active_tracked_prompts", "runs": [], "prompts": 0}
    params = _params_from_config(cfg)
    prompts = build_prompts(params)
    captured = parse_captures(captures or [])
    capture_engines = sorted({k[0] for k in captured})
    tavily_key = settings.tavily_api_key or ""
    if engines:
        requested = [e.strip().lower() for e in engines if e.strip()]
    else:
        requested = []
        if tavily_key:
            requested.append("tavily")
        if not requested:
            requested = ["tavily"]
    all_engines = list(dict.fromkeys(requested + capture_engines))
    rows: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for engine in all_engines:
        for pr in prompts:
            q = pr["query"]
            ans: dict[str, Any] | None = None
            key = (engine, q.strip().lower())
            if key in captured:
                ans = captured[key]
            elif engine == "tavily":
                if not tavily_key:
                    errors["tavily"] = "no_api_key"
                    continue
                try:
                    ans = await tavily_answer(q, tavily_key)
                except GeoEngineError as e:
                    errors["tavily"] = str(e)
                    logger.warning("geo tavily query %r failed: %s", q, e)
                    continue
            else:
                continue
            sc = score_answer(params, ans["answer"], ans["links"])
            rows.append({"engine": engine, **pr, **sc, "answer_chars": len(ans["answer"] or "")})
    if not rows:
        return {
            "ran": False,
            "reason": "no_answers_scored",
            "errors": errors,
            "runs": [],
            "prompts": len(prompts),
        }
    summ = summarize(rows)
    run_summaries: list[dict[str, Any]] = []
    for engine, s in summ.items():
        run = GeoVisibilityRun(
            org_id=org_id,
            engine=engine,
            queries=s["queries"],
            presence_rate=s["presence_rate"],
            avg_sov=s["avg_sov"],
            citation_rate=s["citation_rate"],
            avg_position=s["avg_position"],
            top_competitors=[list(t) for t in s["top_competitors"]],
            meta={
                "source": "captures" if engine in capture_engines else engine,
                "errors": errors.get(engine, ""),
            },
        )
        db.add(run)
        await db.flush()
        for r in (row for row in rows if row["engine"] == engine):
            db.add(
                GeoQueryResult(
                    run_id=run.id,
                    org_id=org_id,
                    engine=engine,
                    query=r["query"],
                    city=r["city"],
                    service=r["service"],
                    kind=r["kind"],
                    brand_appeared=r["brand_appeared"],
                    position=r["position"],
                    citation_present=r["citation_present"],
                    sov=r["sov"],
                    competitors_named=r["competitors_named"],
                    answer_chars=r["answer_chars"],
                )
            )
        run_summaries.append(
            {
                "run_id": str(run.id),
                "engine": engine,
                "queries": s["queries"],
                "presence_rate": s["presence_rate"],
                "avg_sov": s["avg_sov"],
                "citation_rate": s["citation_rate"],
                "avg_position": s["avg_position"],
                "top_competitors": [list(t) for t in s["top_competitors"]],
            }
        )
    await db.flush()
    return {"ran": True, "runs": run_summaries, "prompts": len(prompts), "engines": all_engines}
