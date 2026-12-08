from __future__ import annotations
import uuid
from datetime import datetime
from typing import Any
from src.connectors import get_connector
from src.connectors.base import ConnectorError
from src.connectors.jobber_webhook import EventBusy, JobberWebhookEvent, apply_event, now_utc
from src.connectors.models import ConnectorWebhookEvent
from src.core.scope import Scope
from src.services._errors import InvalidInput, NotFound
from src.services.timeline import record

REPLAY_MAX_ROWS = 500
DEFAULT_RANGE_STATUSES = ("error", "skipped")


def connector_replay(scope: Scope) -> ConnectorReplayService:
    return ConnectorReplayService(scope)


def event_from_ledger(row: ConnectorWebhookEvent) -> JobberWebhookEvent:
    payload = row.payload if isinstance(getattr(row, "payload", None), dict) else None
    provider_account_id = getattr(row, "provider_account_id", None) or ""
    return JobberWebhookEvent(
        topic=row.topic,
        item_id=row.item_id,
        account_id=provider_account_id or None,
        occurred_at=row.occurred_at,
        raw=payload or {},
    )


def _settle_replay_success(row: ConnectorWebhookEvent) -> None:
    row.status = "done"
    row.processed_at = now_utc()


def _settle_replay_error(row: ConnectorWebhookEvent, exc: BaseException) -> None:
    row.status = "error"
    row.error = str(exc)[:500]


def _empty_result(*, skipped: list[dict[str, str]]) -> dict[str, Any]:
    return {"ok": True, "claimed": 0, "applied": 0, "skipped": skipped}


class ConnectorReplayService:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _require_provider(self, provider: str) -> str:
        slug = (provider or "").strip().lower()
        if get_connector(slug) is None:
            raise NotFound(f"unknown connector provider: {provider}")
        return slug

    async def _record_replay(self, row: ConnectorWebhookEvent, *, reason: str) -> None:
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=None,
            kind="connector_webhook_replayed",
            actor=self.scope.actor,
            body=f"connector webhook replayed ({reason})",
            meta={
                "event_id": str(row.id),
                "provider": row.provider,
                "reason": reason,
                "topic": row.topic,
                "item_id": row.item_id,
            },
        )

    async def _load_row(self, provider: str, event_id: uuid.UUID) -> ConnectorWebhookEvent | None:
        stmt = self.scope.select(ConnectorWebhookEvent).where(
            ConnectorWebhookEvent.id == event_id, ConnectorWebhookEvent.provider == provider
        )
        return (await self.db.execute(stmt)).scalars().first()

    async def _replay_loaded(self, row: ConnectorWebhookEvent, *, force: bool) -> dict[str, Any]:
        if row.status == "done" and (not force):
            await self._record_replay(row, reason="already_done")
            return _empty_result(skipped=[{"id": str(row.id), "reason": "already_done"}])
        event = event_from_ledger(row)
        try:
            await apply_event(self.db, org_id=self.scope.organization_id, event=event, ledger=row)
        except EventBusy:
            await self._record_replay(row, reason="busy")
            return _empty_result(skipped=[{"id": str(row.id), "reason": "busy"}])
        except ConnectorError as exc:
            await self.db.refresh(row)
            _settle_replay_error(row, exc)
            await self.db.flush()
            await self._record_replay(row, reason="error")
            return {
                "ok": True,
                "claimed": 1,
                "applied": 0,
                "skipped": [{"id": str(row.id), "reason": "error"}],
            }
        await self.db.refresh(row)
        _settle_replay_success(row)
        await self.db.flush()
        await self._record_replay(row, reason="applied")
        return {"ok": True, "claimed": 1, "applied": 1, "skipped": []}

    async def replay_event(
        self, provider: str, event_id: uuid.UUID, *, force: bool = False
    ) -> dict[str, Any]:
        provider = self._require_provider(provider)
        row = await self._load_row(provider, event_id)
        if row is None:
            return _empty_result(skipped=[{"id": str(event_id), "reason": "not_found"}])
        return await self._replay_loaded(row, force=force)

    async def replay_range(
        self,
        provider: str,
        *,
        since: datetime,
        until: datetime,
        statuses: list[str] | None = None,
        limit: int | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        provider = self._require_provider(provider)
        if limit is not None and limit > REPLAY_MAX_ROWS:
            raise InvalidInput("replay_range_too_large")
        cap = REPLAY_MAX_ROWS if limit is None else limit
        if cap < 1:
            raise InvalidInput("replay_range_too_large")
        wanted = list(statuses) if statuses is not None else list(DEFAULT_RANGE_STATUSES)
        if force and statuses is None:
            wanted = [*DEFAULT_RANGE_STATUSES, "done"]
        if not force:
            wanted = [status for status in wanted if status != "done"]
        if not wanted:
            return _empty_result(skipped=[])
        stmt = (
            self.scope.select(ConnectorWebhookEvent)
            .where(
                ConnectorWebhookEvent.provider == provider,
                ConnectorWebhookEvent.occurred_at >= since,
                ConnectorWebhookEvent.occurred_at <= until,
                ConnectorWebhookEvent.status.in_(wanted),
            )
            .order_by(ConnectorWebhookEvent.occurred_at, ConnectorWebhookEvent.id)
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        if len(rows) > cap:
            raise InvalidInput("replay_range_too_large")
        claimed = 0
        applied = 0
        skipped: list[dict[str, str]] = []
        for row in rows:
            one = await self._replay_loaded(row, force=force)
            claimed += int(one.get("claimed") or 0)
            applied += int(one.get("applied") or 0)
            skipped.extend(one.get("skipped") or [])
        return {"ok": True, "claimed": claimed, "applied": applied, "skipped": skipped}
