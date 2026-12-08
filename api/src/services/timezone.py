from __future__ import annotations

DEFAULT_TZ = "UTC"


def timezone_from_settings(settings: dict | None, fallback: str | None = DEFAULT_TZ) -> str:
    fb = fallback or DEFAULT_TZ
    if isinstance(settings, dict):
        stored = settings.get("timezone")
        if isinstance(stored, str) and stored.strip():
            return stored.strip()
    return fb


def org_timezone(org: object | None, fallback: str | None = DEFAULT_TZ) -> str:
    return timezone_from_settings(
        getattr(org, "settings", None) if org is not None else None, fallback
    )


async def org_display_tz(db, org_id, fallback: str | None = DEFAULT_TZ) -> str:
    from sqlalchemy import select
    from src.core.models.organization import Organization

    settings = (
        await db.execute(select(Organization.settings).where(Organization.id == org_id))
    ).scalar_one_or_none()
    return timezone_from_settings(settings, fallback)
