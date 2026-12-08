from __future__ import annotations
import uuid
from datetime import datetime
from datetime import timezone as dt_timezone
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_ORG_TZ = "UTC"
LOCAL_MIDNIGHT_SQL = "(date_trunc('day', now() AT TIME ZONE :tz) AT TIME ZONE :tz)"


async def org_timezone(db: AsyncSession, org_id: uuid.UUID | str) -> str:
    row = (
        await db.execute(
            sa_text(
                "SELECT COALESCE(settings->>'timezone', :d) FROM crm.organizations WHERE id = :org"
            ),
            {"d": DEFAULT_ORG_TZ, "org": str(org_id)},
        )
    ).scalar()
    return row or DEFAULT_ORG_TZ


def timezone_from_settings(settings: dict | None) -> str:
    tz = (settings or {}).get("timezone")
    if isinstance(tz, str) and tz.strip():
        return tz.strip()
    return DEFAULT_ORG_TZ


def local_today(tzname: str) -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(tzname)).date().isoformat()
    except Exception:
        return datetime.now(dt_timezone.utc).date().isoformat()
