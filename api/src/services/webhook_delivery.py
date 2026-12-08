import hashlib
import hmac
import json

from sqlalchemy import select
from src.core.models.crm import Tenant
from src.services.url_guard import safe_request


async def signing_key(db, org_id):
    return await db.scalar(select(Tenant.webhook_signing_secret).where(Tenant.org_id == org_id))


async def deliver(url, payload, key):
    if not key:
        raise ValueError("Configure workspace webhook signing in integration settings")
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    signature = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
    return await safe_request("POST", url, content=body, timeout=5,
                              headers={"Content-Type": "application/json", "X-CRM-Signature": signature})
