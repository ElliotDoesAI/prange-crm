from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import func, select
from src.core.models.activity import Activity
from src.core.models.crm import Contact
from src.core.scope import Scope
from src.services import reputation as rep
from src.services._errors import Conflict

logger = logging.getLogger(__name__)


class ReputationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _config(self) -> dict[str, Any]:
        return rep.normalize_config((self.scope.organization.settings or {}).get("reputation"))

    async def _persist_config(self, blob: dict[str, Any]) -> None:
        settings_obj = dict(self.scope.organization.settings or {})
        settings_obj["reputation"] = blob
        self.scope.organization.settings = settings_obj
        await self.db.flush()

    def config(self) -> dict[str, Any]:
        return self._config()

    async def put_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        blob = rep.apply_config_update(
            (self.scope.organization.settings or {}).get("reputation"), updates
        )
        await self._persist_config(blob)
        cfg = rep.normalize_config(blob)
        logger.info(
            "reputation.config_updated org=%s place_id=%s configured=%s auto_send=%s",
            self.scope.organization_id,
            cfg["place_id"],
            cfg["configured"],
            cfg["auto_send"],
        )
        return cfg

    async def overview(self) -> dict[str, Any]:
        cfg = self._config()
        total = (
            await self.db.execute(
                select(func.count())
                .select_from(Activity)
                .where(
                    Activity.org_id == self.scope.organization_id,
                    Activity.meta["review_request"].astext == "true",
                )
            )
        ).scalar_one()
        reviews = cfg["reviews"]
        ratings: list[float] = [
            float(r["rating"])
            for r in reviews
            if isinstance(r, dict) and isinstance(r.get("rating"), (int, float))
        ]
        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
        return {
            "configured": cfg["configured"],
            "review_url": cfg["review_url"],
            "place_id": cfg["place_id"],
            "requests_total": int(total),
            "reviews_count": len(reviews),
            "avg_rating": avg_rating,
            "live_reviews_available": False,
        }

    async def list_requests(self, *, limit: int) -> dict[str, Any]:
        rows = (
            await self.db.execute(
                select(Activity, Contact)
                .join(Contact, Contact.id == Activity.contact_id, isouter=True)
                .where(
                    Activity.org_id == self.scope.organization_id,
                    Activity.meta["review_request"].astext == "true",
                )
                .order_by(Activity.created_at.desc())
                .limit(limit)
            )
        ).all()
        out = []
        for act, contact in rows:
            meta = act.meta or {}
            is_draft = bool(meta.get("suggestion")) and (not meta.get("sent"))
            out.append(
                {
                    "id": str(act.id),
                    "contact_id": str(act.contact_id) if act.contact_id else None,
                    "contact_name": contact.full_name if contact else None,
                    "channel": meta.get("channel", "sms"),
                    "body": act.body,
                    "status": "draft" if is_draft else "sent",
                    "created_at": act.created_at.isoformat() if act.created_at else None,
                }
            )
        return {"requests": out}

    async def create_requests(
        self, *, contact_ids: list[uuid.UUID], channel: str, template: str | None
    ) -> dict[str, Any]:
        cfg = self._config()
        if not cfg["configured"]:
            raise Conflict("reputation not configured - set a Google place_id or review_url first")
        request_template = (template or "").strip() or cfg["request_template"]
        review_url = cfg["review_url"]
        company = self.scope.organization.name or ""
        contacts = (
            (
                await self.db.execute(
                    select(Contact).where(
                        Contact.org_id == self.scope.organization_id, Contact.id.in_(contact_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        found = {c.id for c in contacts}
        drafted = 0
        skipped: list[str] = []
        for cid in contact_ids:
            if cid not in found:
                skipped.append(str(cid))
        for contact in contacts:
            await rep.draft_review_request(
                self.db,
                org_id=self.scope.organization_id,
                contact=contact,
                company=company,
                review_url=review_url,
                template=request_template,
                channel=channel,
            )
            drafted += 1
        logger.info(
            "reputation.requests_drafted org=%s drafted=%s skipped=%s",
            self.scope.organization_id,
            drafted,
            len(skipped),
        )
        return {"drafted": drafted, "skipped": skipped, "review_url": review_url}

    def list_reviews(self) -> dict[str, Any]:
        cfg = self._config()
        return {
            "reviews": cfg["reviews"],
            "review_url": cfg["review_url"],
            "live_reviews_available": False,
        }
