from __future__ import annotations
import json
import logging
import uuid
from datetime import date, timedelta
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors import REGISTRY, get_connector
from src.connectors.base import ConnectorError
from src.connectors.models import ConnectorAccount
from src.core.models.activity import Activity
from src.core.oauth_state import sign_connector
from src.core.scope import Scope
from src.services._errors import BadRequest, NotFound, Unauthorized

logger = logging.getLogger(__name__)


def require_provider(provider: str) -> type:
    cls = get_connector(provider)
    if cls is None:
        raise NotFound(f"unknown connector provider: {provider}")
    return cls


class ConnectorWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(self) -> list[dict[str, Any]]:
        rows = (
            (
                await self.db.execute(
                    select(ConnectorAccount).where(
                        ConnectorAccount.org_id == self.scope.organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        by_provider = {r.provider: r for r in rows}
        out: list[dict[str, Any]] = []
        for provider in REGISTRY:
            acct = by_provider.get(provider)
            meta = (acct.meta if acct else None) or {}
            has_token = acct is not None and bool(acct.access_token)
            status = meta.get("status") or ("connected" if has_token else None)
            out.append(
                {
                    "provider": provider,
                    "connected": has_token,
                    "external_account_id": acct.external_account_id if acct else None,
                    "account_name": meta.get("account_name"),
                    "scopes": acct.scopes if acct else None,
                    "last_sync_at": meta.get("last_sync_at"),
                    "status": status,
                    "last_error": meta.get("last_error"),
                }
            )
        return out

    def authorize_url(self, provider: str, *, redirect_uri: str) -> str:
        cls = require_provider(provider)
        connector = cls(self.scope.organization_id, self.db)
        try:
            return connector.authorize_url(
                redirect_uri=redirect_uri,
                state=sign_connector(self.scope.organization_id, cls.provider),
            )
        except ConnectorError as exc:
            raise BadRequest(str(exc)) from exc

    async def sync(self, provider: str) -> dict[str, Any]:
        cls = require_provider(provider)
        connector = cls(self.scope.organization_id, self.db)
        try:
            result = await connector.sync()
        except ConnectorError as exc:
            raise BadRequest(str(exc)) from exc
        return {"ok": True, "result": result.as_dict()}

    async def disconnect(self, provider: str) -> dict[str, Any]:
        cls = require_provider(provider)
        connector = cls(self.scope.organization_id, self.db)
        acct = await connector.load_account()
        if acct is None:
            raise NotFound(f"{provider} is not connected for this org")
        external_account_id = acct.external_account_id
        outcome = "local_only"
        error_detail: str | None = None
        if getattr(cls, "supports_remote_revoke", False):
            try:
                await connector.revoke_remote()
                outcome = "revoked"
            except ConnectorError as exc:
                outcome = "revoke_failed"
                error_detail = str(exc)[:300]
        self.db.add(
            Activity(
                org_id=self.scope.organization_id,
                kind="connector_disconnected",
                actor=self.scope.actor,
                body=f"connector {provider} disconnected ({outcome})",
                meta={
                    "provider": provider,
                    "outcome": outcome,
                    "external_account_id": external_account_id,
                    **({"error": error_detail} if error_detail else {}),
                },
            )
        )
        await self.db.flush()
        await self.db.delete(acct)
        await self.db.flush()
        return {"ok": True, "provider": provider, "outcome": outcome}

    async def jobber_visits(self, *, start: date | None, end: date | None) -> list[dict[str, Any]]:
        from src.connectors.jobber import JobberConnector

        range_start = start or date.today()
        range_end = end or range_start + timedelta(days=30)
        connector = JobberConnector(self.scope.organization_id, self.db)
        acct = await connector.load_account()
        if acct is None or not acct.access_token:
            return []
        try:
            token = acct.access_token
            try:
                visits = await connector.fetch_visits(token, range_start, range_end)
            except ConnectorError as exc:
                if "http_401" not in str(exc):
                    raise
                token = await connector.refresh()
                visits = await connector.fetch_visits(token, range_start, range_end)
        except Exception as exc:
            logger.warning(
                "connectors.jobber_visits org=%s %s", self.scope.organization_id, str(exc)[:200]
            )
            return []
        return [
            {
                "id": visit["id"],
                "title": visit["title"],
                "start": visit["start_at"].isoformat() if visit["start_at"] else None,
                "end": visit["end_at"].isoformat() if visit["end_at"] else None,
                "all_day": visit["all_day"],
                "status": visit["status"],
                "client_name": visit["client_name"],
            }
            for visit in visits
        ]


class ConnectorOAuth:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def exchange_for_org(
        self,
        provider: str,
        *,
        org_id: uuid.UUID,
        code: str,
        redirect_uri: str,
        realm_id: str | None,
    ) -> bool:
        cls = require_provider(provider)
        connector = cls(org_id, self.db)
        try:
            await connector.exchange_code(code=code, redirect_uri=redirect_uri, realm_id=realm_id)
        except ConnectorError as exc:
            logger.error("connectors.%s.exchange_failed: %s", provider, exc)
            return False
        return True


class ConnectorHooks:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def jobber_webhook(self, raw: bytes, signature: str | None) -> dict[str, Any]:
        from src.connectors import jobber_webhook as jw

        if not jw.verify_signature(raw, signature):
            raise Unauthorized("bad signature")
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BadRequest("invalid json") from exc
        event = jw.parse_event(body)
        if event is None:
            return {"ok": True, "skipped": "unparseable_event"}
        org_id = await jw.resolve_org_id(self.db, event)
        ledger, is_new = await jw.record_event(self.db, org_id=org_id, event=event)
        if not is_new:
            return {"ok": True, "deduped": True}
        if org_id is None:
            ledger.status = "skipped"
            ledger.error = "org_unresolved"
            await self.db.flush()
            return {"ok": True, "skipped": "org_unresolved"}
        if event.topic not in jw.HANDLED_TOPICS:
            ledger.status = "skipped"
            await self.db.flush()
            return {"ok": True, "skipped": "unhandled_topic", "topic": event.topic}
        try:
            summary = await jw.apply_event(self.db, org_id=org_id, event=event)
            ledger.status = "done"
            ledger.processed_at = jw.now_utc()
            await self.db.flush()
        except ConnectorError as exc:
            ledger.status = "error"
            ledger.error = str(exc)[:500]
            await self.db.flush()
            return {"ok": True, "error": str(exc)[:200], "topic": event.topic}
        return {"ok": True, "result": summary}
