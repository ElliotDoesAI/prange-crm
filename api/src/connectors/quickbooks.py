from __future__ import annotations
import logging
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from src.connectors.base import Connector, ConnectorError, SyncResult, TokenBundle
from src.connectors.models import ConnectorRevenue
from src.connectors.quickbooks_client import (
    QuickBooksAuthError,
    QuickBooksClient,
    QuickBooksError,
    build_authorize_url,
    exchange_code as qbo_exchange_code,
    load_config,
    project_customer,
    refresh_token as qbo_refresh,
    revoke_token as qbo_revoke_token,
    _normalize_phone,
)
from src.core.models.crm import Contact

logger = logging.getLogger(__name__)
INITIAL_BACKFILL_DAYS = 365
TOKEN_REFRESH_MARGIN = timedelta(minutes=5)
MAX_CUSTOMERS_PER_RUN = 500
PAGE_SIZE = 100
PROVIDER = "quickbooks"


class QuickBooksConnector(Connector):
    provider = PROVIDER
    supports_remote_revoke = True

    def authorize_url(self, *, redirect_uri: str, state: str) -> str:
        try:
            return build_authorize_url(state=state, redirect_uri=redirect_uri)
        except QuickBooksError as exc:
            raise ConnectorError(str(exc)) from exc

    async def exchange_code(
        self, *, code: str, redirect_uri: str, realm_id: str | None = None
    ) -> TokenBundle:
        if not realm_id:
            raise ConnectorError("QuickBooks callback missing realmId - cannot connect")
        try:
            payload = await qbo_exchange_code(
                code=code, realm_id=realm_id, redirect_uri=redirect_uri
            )
        except QuickBooksError as exc:
            raise ConnectorError(f"quickbooks token exchange failed: {exc}") from exc
        bundle = TokenBundle(
            access_token=payload.access_token,
            refresh_token=payload.refresh_token,
            expires_in=payload.expires_in,
            external_account_id=realm_id,
            meta={
                "status": "connected",
                "realm_id": realm_id,
                "environment": load_config().environment,
                "connected_at": datetime.now(timezone.utc).isoformat(),
                "consecutive_failures": 0,
                "last_error": None,
            },
        )
        await self.save_tokens(bundle)
        try:
            client = QuickBooksClient(access_token=payload.access_token, realm_id=realm_id)
            name = await client.get_company_name()
            if name:
                await self.update_meta({"account_name": name, "company_name": name})
        except (QuickBooksError, Exception) as exc:
            logger.info("quickbooks.company_name.skipped: %s", str(exc)[:200])
        return bundle

    async def revoke_remote(self) -> None:
        acct = await self.require_account()
        token = acct.access_token or acct.refresh_token or ""
        if not token:
            raise ConnectorError("quickbooks account has no stored token to revoke")
        try:
            await qbo_revoke_token(token=token)
        except QuickBooksAuthError as exc:
            raise ConnectorError(f"quickbooks revoke unauthorized: {exc}") from exc
        except QuickBooksError as exc:
            raise ConnectorError(f"quickbooks revoke failed: {exc}") from exc

    async def refresh(self) -> str:
        acct = await self.require_account()
        if not acct.refresh_token:
            await self._mark_error("no refresh token; reconnect")
            raise ConnectorError("quickbooks account has no refresh token; reconnect")
        try:
            payload = await qbo_refresh(refresh_token=acct.refresh_token)
        except QuickBooksAuthError as exc:
            await self._mark_error(f"refresh unauthorized: {exc}")
            raise ConnectorError(f"quickbooks refresh unauthorized: {exc}") from exc
        except QuickBooksError as exc:
            raise ConnectorError(f"quickbooks refresh failed: {exc}") from exc
        await self.save_tokens(
            TokenBundle(
                access_token=payload.access_token,
                refresh_token=payload.refresh_token,
                expires_in=payload.expires_in,
            )
        )
        try:
            await self.db.commit()
        except Exception:
            pass
        return payload.access_token

    async def _mark_error(self, message: str) -> None:
        acct = await self.load_account()
        if acct is None:
            return
        meta = dict(acct.meta or {})
        meta["status"] = "error"
        meta["last_error"] = message[:500]
        meta["consecutive_failures"] = int(meta.get("consecutive_failures") or 0) + 1
        meta["last_error_at"] = datetime.now(timezone.utc).isoformat()
        acct.meta = meta
        await self.db.flush()

    async def _mark_connected(self) -> None:
        acct = await self.load_account()
        if acct is None:
            return
        meta = dict(acct.meta or {})
        meta["status"] = "connected"
        meta["last_error"] = None
        meta["consecutive_failures"] = 0
        acct.meta = meta
        await self.db.flush()

    async def sync(self) -> SyncResult:
        acct = await self.require_account()
        realm_id = acct.external_account_id or (acct.meta or {}).get("realm_id")
        if not realm_id:
            await self._mark_error("missing realm_id")
            raise ConnectorError("quickbooks account missing realm_id; reconnect")
        realm_id = str(realm_id)
        token = await self._active_access_token(acct)
        try:
            return await self._run_sync(realm_id, token)
        except QuickBooksAuthError:
            token = await self.refresh()
            try:
                return await self._run_sync(realm_id, token)
            except QuickBooksAuthError as exc:
                await self._mark_error(f"sync unauthorized: {exc}")
                raise ConnectorError(f"quickbooks sync unauthorized: {exc}") from exc
        except QuickBooksError as exc:
            raise ConnectorError(f"quickbooks sync failed: {exc}") from exc

    async def _active_access_token(self, acct) -> str:
        margin = datetime.now(timezone.utc) + TOKEN_REFRESH_MARGIN
        if acct.access_token and acct.expires_at and (acct.expires_at > margin):
            return acct.access_token
        return await self.refresh()

    async def _run_sync(self, realm_id: str, token: str) -> SyncResult:
        acct = await self.require_account()
        client = QuickBooksClient(access_token=token, realm_id=realm_id)
        result = SyncResult(provider=self.provider)
        meta = dict(acct.meta or {})
        since = _parse_iso(meta.get("sync_cursor"))
        if since is None:
            since = datetime.now(timezone.utc) - timedelta(days=INITIAL_BACKFILL_DAYS)
        new_cursor = datetime.now(timezone.utc)
        contact_by_email: dict[str, Contact] = {}
        contact_by_phone: dict[str, Contact] = {}
        seen = 0
        start = 1
        pages = 0
        while seen < MAX_CUSTOMERS_PER_RUN:
            customers = await client.query_customers(
                updated_after=since, start_position=start, max_results=PAGE_SIZE
            )
            if not customers:
                break
            pages += 1
            seen += len(customers)
            for node in customers:
                proj = project_customer(node)
                cust_id = proj["qbo_customer_id"]
                if not cust_id:
                    continue
                contact = await self._match_contact(proj, contact_by_email, contact_by_phone)
                if contact is None:
                    result.detail = result.detail or {}
                    result.detail["unmatched_customers"] = (
                        int(result.detail.get("unmatched_customers", 0)) + 1
                    )
                    continue
                paid = await client.get_paid_invoices(customer_id=cust_id)
                for inv in paid:
                    if not inv.invoice_id or inv.paid_cents <= 0:
                        continue
                    await self._upsert_revenue(
                        external_id=inv.invoice_id,
                        contact_id=contact.id,
                        amount_cents=inv.paid_cents,
                        occurred_at=inv.occurred_at,
                        meta={
                            "qbo_customer_id": cust_id,
                            "doc_number": inv.doc_number,
                            "total_cents": inv.total_cents,
                            "balance_cents": inv.balance_cents,
                        },
                    )
                    result.opportunities_upserted += 1
                    result.revenue_total += inv.paid_cents / 100.0
            if len(customers) < PAGE_SIZE:
                break
            start += PAGE_SIZE
        result.pages = pages
        result.activities_recorded = result.opportunities_upserted
        await self.update_meta(
            {
                "sync_cursor": new_cursor.isoformat(),
                "last_sync_at": datetime.now(timezone.utc).isoformat(),
                "last_sync": result.as_dict(),
                "customers_seen": seen,
            }
        )
        await self._mark_connected()
        return result

    async def _match_contact(
        self, proj: dict, contact_by_email: dict[str, Contact], contact_by_phone: dict[str, Contact]
    ) -> Contact | None:
        phone = _normalize_phone(proj.get("phone"))
        ekey = (proj.get("email") or "").strip().lower() or None
        if phone and phone in contact_by_phone:
            return contact_by_phone[phone]
        if ekey and ekey in contact_by_email:
            return contact_by_email[ekey]
        existing: Contact | None = None
        if phone:
            existing = (
                await self.db.execute(
                    select(Contact).where(Contact.org_id == self.org_id, Contact.phone == phone)
                )
            ).scalar_one_or_none()
        if existing is None and ekey:
            existing = (
                (
                    await self.db.execute(
                        select(Contact).where(Contact.org_id == self.org_id, Contact.email == ekey)
                    )
                )
                .scalars()
                .first()
            )
        if existing is not None:
            if phone:
                contact_by_phone[phone] = existing
            if ekey:
                contact_by_email[ekey] = existing
        return existing

    async def _upsert_revenue(
        self,
        *,
        external_id: str,
        contact_id: uuid.UUID | None,
        amount_cents: int,
        occurred_at: datetime | None,
        meta: dict | None = None,
    ) -> ConnectorRevenue:
        row = (
            (
                await self.db.execute(
                    select(ConnectorRevenue).where(
                        ConnectorRevenue.org_id == self.org_id,
                        ConnectorRevenue.source == self.provider,
                        ConnectorRevenue.kind == "invoice",
                        ConnectorRevenue.external_id == external_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            row = ConnectorRevenue(
                org_id=self.org_id,
                source=self.provider,
                external_id=external_id,
                kind="invoice",
                contact_id=contact_id,
                amount_cents=amount_cents,
                currency="usd",
                occurred_at=occurred_at,
                meta=meta,
            )
            self.db.add(row)
        else:
            row.amount_cents = amount_cents
            if contact_id is not None:
                row.contact_id = contact_id
            if occurred_at is not None:
                row.occurred_at = occurred_at
            if meta is not None:
                merged = dict(row.meta or {})
                merged.update(meta)
                row.meta = merged
        await self.db.flush()
        return row


def _parse_iso(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError):
        return None
