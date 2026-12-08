from __future__ import annotations
import logging
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.integrations.google_mail import calendar_freebusy_scope_granted
from src.services import notifications as notifications_svc
from src.services.health_signals import HealthSignals, assemble_banners

log = logging.getLogger(__name__)


class HealthNudges:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def calendar_disconnected(self, org_id: object) -> bool:
        try:
            res = await self.db.execute(
                text(
                    "\n                    SELECT scopes\n                    FROM crm.email_accounts\n                    WHERE org_id = :org\n                    "
                ),
                {"org": org_id},
            )
            rows = res.fetchall()
            if not rows:
                return False
            return not any((calendar_freebusy_scope_granted(r[0]) for r in rows))
        except Exception as exc:
            log.debug("health.calendar_signal_skip %s", str(exc)[:200])
            return False

    async def banners(self, org_id: object) -> list[dict[str, Any]]:
        signals = HealthSignals(calendar_disconnected=await self.calendar_disconnected(org_id))
        return assemble_banners(signals)


class NotificationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def health_banners(self) -> list[dict[str, Any]]:
        return await HealthNudges(self.db).banners(self.scope.organization_id)

    async def list(self, *, limit: int, offset: int) -> dict[str, Any]:
        user_id = self.scope.user_id
        org_id = self.scope.organization_id
        cursor = await notifications_svc.get_read_cursor(self.db, user_id=user_id, org_id=org_id)
        since = cursor or notifications_svc.default_since()
        items, total = await notifications_svc.list_notifications(
            self.db, org_id=org_id, user_id=user_id, limit=limit, offset=offset
        )
        for item in items:
            item["read"] = datetime.fromisoformat(item["created_at"]) <= since
        return {"notifications": items, "total": total, "limit": limit, "offset": offset}

    async def unread_count(self) -> dict[str, Any]:
        unread = await notifications_svc.cached_unread_count(
            self.db, org_id=self.scope.organization_id, user_id=self.scope.user_id
        )
        return {"unread": unread}

    async def mark_read(self, at: datetime | None) -> dict[str, Any]:
        stamp = at or datetime.now(timezone.utc)
        read_at = await notifications_svc.set_read_cursor(
            self.db, user_id=self.scope.user_id, org_id=self.scope.organization_id, at=stamp
        )
        notifications_svc.invalidate_unread_count(
            org_id=self.scope.organization_id, user_id=self.scope.user_id
        )
        return {"unread": 0, "read_at": read_at.isoformat()}
