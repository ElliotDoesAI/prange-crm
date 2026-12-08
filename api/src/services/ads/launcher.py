from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from src.core.models.ads import AdConnection, AdLaunch, AdTemplate
from src.services.ads import google_launch, meta_launch
from src.services.ads.templates import render_template
from src.services.timeline import record

logger = logging.getLogger(__name__)


def build_utm(launch: AdLaunch, rendered: dict[str, Any]) -> dict[str, Any]:
    answers = launch.answers or {}
    destination = rendered.get("destination") or {}
    utm_campaign = (
        answers.get("utm_campaign")
        or destination.get("utm_campaign")
        or (launch.name or f"launch-{launch.id}")
    )
    default_source = {"meta": "facebook"}.get(launch.provider, "google")
    default_medium = "paid_social" if launch.provider == "meta" else "cpc"
    return {
        "utm_source": destination.get("utm_source") or default_source,
        "utm_medium": destination.get("utm_medium") or default_medium,
        "utm_campaign": utm_campaign,
        "launch_id": str(launch.id),
        "provider": launch.provider,
    }


async def run_launch(db: AsyncSession, launch_id: uuid.UUID) -> AdLaunch:
    launch = (
        await db.execute(select(AdLaunch).where(AdLaunch.id == launch_id))
    ).scalar_one_or_none()
    if launch is None:
        raise ValueError(f"AdLaunch {launch_id} not found")
    if launch.status in ("paused_live", "active"):
        return launch
    launch.status = "launching"
    await db.flush()
    try:
        connection = None
        if launch.connection_id:
            connection = (
                await db.execute(
                    select(AdConnection).where(AdConnection.id == launch.connection_id)
                )
            ).scalar_one_or_none()
        if connection is None:
            raise ValueError("Launch is missing a valid ad connection")
        template = None
        if launch.template_id:
            template = (
                await db.execute(select(AdTemplate).where(AdTemplate.id == launch.template_id))
            ).scalar_one_or_none()
        structure = (
            (template.structure if template else None) or (launch.meta or {}).get("structure") or {}
        )
        answers = dict(launch.answers or {})
        utm = build_utm(launch, render_template(structure, answers))
        answers.setdefault("utm_campaign", utm["utm_campaign"])
        rendered = render_template(structure, answers)
        if launch.provider == "meta":
            external = await meta_launch.launch_meta(
                connection=connection,
                rendered=rendered,
                answers=answers,
                name=launch.name or f"Launch {launch.id}",
                budget_cents=launch.budget_cents or None,
            )
        elif launch.provider == "google":
            external = await google_launch.launch_google(
                connection=connection,
                rendered=rendered,
                answers=answers,
                name=launch.name or f"Launch {launch.id}",
                budget_cents=launch.budget_cents or None,
            )
        else:
            raise ValueError(f"Unknown provider: {launch.provider}")
        launch.external_ids = external
        launch.utm = utm
        launch.status = "paused_live"
        launch.error = None
        flag_modified(launch, "external_ids")
        flag_modified(launch, "utm")
        await db.flush()
        await record(
            db,
            org_id=launch.org_id,
            contact_id=None,
            kind="note",
            actor="system:ads",
            body=f"Ad launch '{launch.name}' created PAUSED on {launch.provider}.",
            meta={
                "event": "ad_launch_created",
                "launch_id": str(launch.id),
                "provider": launch.provider,
                "external_ids": external,
                "status": "paused_live",
            },
        )
        logger.info(
            "ad launch %s -> paused_live (%s) external=%s", launch.id, launch.provider, external
        )
    except Exception as exc:
        launch.status = "failed"
        launch.error = str(exc)[:2000]
        await db.flush()
        logger.warning("ad launch %s failed: %s", launch_id, exc)
    return launch
