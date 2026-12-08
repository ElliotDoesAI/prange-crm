from __future__ import annotations
import abc
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors.leases import (
    EVENT_LEASE_SECONDS,
    SYNC_LEASE_SECONDS,
    Claim,
    claim,
    finish,
    reap_expired,
)
from src.connectors.models import ConnectorAccount
from src.core.crypto import reseal_legacy_token


class ConnectorError(RuntimeError):
    pass


@dataclass
class TokenBundle:
    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None
    scope: str | None = None
    external_account_id: str | None = None
    meta: dict[str, Any] | None = None

    @property
    def expires_at(self) -> datetime | None:
        if self.expires_in is None:
            return None
        return datetime.now(timezone.utc) + timedelta(seconds=self.expires_in)


@dataclass
class SyncResult:
    provider: str
    contacts_upserted: int = 0
    opportunities_upserted: int = 0
    activities_recorded: int = 0
    revenue_total: float = 0.0
    pages: int = 0
    detail: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "contacts_upserted": self.contacts_upserted,
            "opportunities_upserted": self.opportunities_upserted,
            "activities_recorded": self.activities_recorded,
            "revenue_total": round(self.revenue_total, 2),
            "pages": self.pages,
            "detail": self.detail or {},
        }


class Connector(abc.ABC):
    provider: str = ""
    supports_remote_revoke: bool = False

    def __init__(self, org_id: uuid.UUID, db: AsyncSession) -> None:
        self.org_id = org_id
        self.db = db

    @abc.abstractmethod
    def authorize_url(self, *, redirect_uri: str, state: str) -> str:
        pass

    @abc.abstractmethod
    async def exchange_code(
        self, *, code: str, redirect_uri: str, realm_id: str | None = None
    ) -> TokenBundle:
        pass

    @abc.abstractmethod
    async def refresh(self) -> str:
        pass

    @abc.abstractmethod
    async def sync(self) -> SyncResult:
        pass

    async def load_account(self) -> ConnectorAccount | None:
        return (
            await self.db.execute(
                select(ConnectorAccount).where(
                    ConnectorAccount.org_id == self.org_id,
                    ConnectorAccount.provider == self.provider,
                )
            )
        ).scalar_one_or_none()

    async def require_account(self) -> ConnectorAccount:
        acct = await self.load_account()
        if acct is None:
            raise ConnectorError(f"{self.provider} is not connected for this org")
        return acct

    async def revoke_remote(self) -> None:
        raise ConnectorError(
            f"{self.provider} has no proved server-side revocation; local delete only"
        )

    async def save_tokens(self, bundle: TokenBundle) -> ConnectorAccount:
        acct = await self.load_account()
        if acct is None:
            acct = ConnectorAccount(org_id=self.org_id, provider=self.provider)
            self.db.add(acct)
        else:
            await reseal_legacy_token(self.db, acct, "access_token")
            await reseal_legacy_token(self.db, acct, "refresh_token")
        acct.access_token = bundle.access_token
        if bundle.refresh_token is not None:
            acct.refresh_token = bundle.refresh_token
        if bundle.scope is not None:
            acct.scopes = bundle.scope
        if bundle.expires_in is not None:
            acct.expires_at = bundle.expires_at
        if bundle.external_account_id is not None:
            acct.external_account_id = bundle.external_account_id
        if bundle.meta is not None:
            merged = dict(acct.meta or {})
            merged.update(bundle.meta)
            acct.meta = merged
        await self.db.flush()
        return acct

    async def update_meta(self, patch: dict[str, Any]) -> None:
        acct = await self.require_account()
        merged = dict(acct.meta or {})
        merged.update(patch)
        acct.meta = merged
        await self.db.flush()

    async def busy_intervals(
        self, range_start: date, range_end: date
    ) -> list[tuple[datetime, datetime]]:
        return []

    async def _ping(self, access_token: str) -> str:
        return "refresh_ok"

    async def health_check(self) -> tuple[bool, str]:
        ok = False
        detail = ""
        try:
            token = await self.refresh()
            detail = await self._ping(token)
            ok = True
        except Exception as exc:
            detail = f"{type(exc).__name__}: {str(exc)[:200]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        if ok:
            await self.update_meta(
                {
                    "status": "healthy",
                    "last_health_check": now_iso,
                    "consecutive_failures": 0,
                    "last_error": None,
                }
            )
        else:
            acct = await self.require_account()
            fails = int((acct.meta or {}).get("consecutive_failures") or 0) + 1
            await self.update_meta(
                {
                    "status": "error",
                    "last_health_check": now_iso,
                    "consecutive_failures": fails,
                    "last_error": detail,
                }
            )
        return (ok, detail)
