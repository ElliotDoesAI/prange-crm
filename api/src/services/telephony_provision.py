from __future__ import annotations
import logging
import uuid
import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings

logger = logging.getLogger(__name__)
_HTTP_TIMEOUT = 30.0


class ProvisionError(Exception):
    pass


async def _resolve_location_id(db: AsyncSession, org_id: uuid.UUID) -> str:
    row = (
        await db.execute(
            text("SELECT location_id FROM crm.tenants WHERE org_id = :org"), {"org": org_id}
        )
    ).first()
    if row is None or not row[0]:
        raise ProvisionError("org has no telephony tenant (location_id)")
    return str(row[0])


async def _order_via_telephony(location_id: str, area_code: str) -> dict:
    base = (settings.telephony_base_url or "").rstrip("/")
    if not base:
        raise ProvisionError("telephony_base_url not configured")
    secret = settings.telephony_shared_secret or ""
    headers = {"X-CRM-Secret": secret} if secret else {}
    url = f"{base}/internal/numbers/provision"
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                url, json={"location_id": location_id, "area_code": area_code}, headers=headers
            )
    except httpx.HTTPError as exc:
        raise ProvisionError("telephony.transport_error") from exc
    if resp.status_code != 200:
        logger.warning("telephony_provision.order_failed status=%s", resp.status_code)
        raise ProvisionError(f"telephony_provision.order_failed status={resp.status_code}")
    data = resp.json() if resp.content else {}
    number = data.get("number")
    if not number:
        raise ProvisionError("telephony provision returned no number")
    return {"number": number, "telnyx_id": data.get("telnyx_id")}


async def provision_number_for_org(db: AsyncSession, org_id: uuid.UUID, area_code: str) -> dict:
    area_code = (area_code or "").strip()
    if not (area_code.isdigit() and len(area_code) == 3):
        raise ProvisionError("area_code must be a 3-digit NANP code")
    location_id = await _resolve_location_id(db, org_id)
    result = await _order_via_telephony(location_id, area_code)
    number = result["number"]
    telnyx_id = result.get("telnyx_id")
    await db.execute(
        text(
            "\n            INSERT INTO crm.numbers (org_id, number, role, status, telnyx_phone_id)\n            VALUES (:org, :number, 'both', 'active', :telnyx_id)\n            ON CONFLICT (number) DO UPDATE\n              SET org_id = EXCLUDED.org_id,\n                  role = 'both',\n                  status = 'active',\n                  telnyx_phone_id = COALESCE(EXCLUDED.telnyx_phone_id, crm.numbers.telnyx_phone_id)\n            "
        ),
        {"org": org_id, "number": number, "telnyx_id": telnyx_id},
    )
    await db.execute(
        text(
            "\n            UPDATE crm.tenants\n            SET sms_number = COALESCE(NULLIF(sms_number, ''), :number),\n                primary_number = COALESCE(NULLIF(primary_number, ''), :number)\n            WHERE org_id = :org\n            "
        ),
        {"org": org_id, "number": number},
    )
    await db.flush()
    logger.info('telephony_provision.ok org=%s telnyx_id=%s', org_id, telnyx_id)
    return {"number": number, "telnyx_id": telnyx_id}
