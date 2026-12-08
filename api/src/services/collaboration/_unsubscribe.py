from __future__ import annotations
import logging
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services import owner_email
from src.services._errors import NotFound

logger = logging.getLogger(__name__)


class Unsubscribe:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def apply(self, token: str) -> tuple[str, str]:
        parsed = owner_email.verify_unsubscribe_token(token)
        if parsed is None:
            raise NotFound("invalid unsubscribe link")
        org_id, email = parsed
        row = (
            await self.db.execute(
                sa_text("SELECT name FROM crm.organizations WHERE id = :org"), {"org": org_id}
            )
        ).first()
        if row is None:
            raise NotFound("invalid unsubscribe link")
        await owner_email.add_suppression(self.db, org_id=org_id, email=email)
        logger.info('owner_email.unsubscribe org=%s outcome=unsubscribed', org_id)
        org_name = (row[0] or "this business").strip() or "this business"
        return (email, org_name)
