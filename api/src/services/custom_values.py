from __future__ import annotations
import re
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import CustomValue

_TOKEN_RE = re.compile("\\{\\{\\s*custom_values\\.([a-z][a-z0-9_]{0,99})\\s*\\}\\}")


async def resolve_custom_values(db: AsyncSession, org_id) -> dict[str, str]:
    rows = (
        await db.execute(
            select(CustomValue.key, CustomValue.value).where(CustomValue.org_id == org_id)
        )
    ).all()
    return {key: value or "" for key, value in rows}


def apply_custom_values(template: str, values: dict[str, str]) -> str:
    if not template or "custom_values" not in template:
        return template

    def _sub(m: "re.Match[str]") -> str:
        key = m.group(1)
        return values.get(key, m.group(0))

    return _TOKEN_RE.sub(_sub, template)
