from __future__ import annotations
import asyncio
import base64
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode
import httpx

INTUIT_AUTHORIZE_URL = "https://appcenter.intuit.com/connect/oauth2"
INTUIT_TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
INTUIT_REVOKE_URL = "https://developer.api.intuit.com/v2/oauth2/tokens/revoke"
INTUIT_SANDBOX_API_BASE = "https://sandbox-quickbooks.api.intuit.com"
INTUIT_PRODUCTION_API_BASE = "https://quickbooks.api.intuit.com"
DEFAULT_INTUIT_SCOPE = "com.intuit.quickbooks.accounting openid profile email phone address"
DEFAULT_MINOR_VERSION = "70"
_DEFAULT_TIMEOUT = 30.0
_RETRY_BACKOFF_SECONDS = 0.5
_RETRY_MAX_ATTEMPTS = 3
_TEST_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _new_async_client(timeout: float = _DEFAULT_TIMEOUT) -> httpx.AsyncClient:
    if _TEST_TRANSPORT is not None:
        return httpx.AsyncClient(timeout=timeout, transport=_TEST_TRANSPORT)
    return httpx.AsyncClient(timeout=timeout)


@dataclass
class IntuitConfig:
    client_id: str
    client_secret: str
    environment: str
    redirect_uri: str | None
    scope: str = DEFAULT_INTUIT_SCOPE
    minor_version: str = DEFAULT_MINOR_VERSION

    @property
    def api_base(self) -> str:
        if (self.environment or "").strip().lower() == "production":
            return INTUIT_PRODUCTION_API_BASE
        return INTUIT_SANDBOX_API_BASE


def load_config() -> IntuitConfig:
    return IntuitConfig(
        client_id=os.environ.get("INTUIT_CLIENT_ID", "").strip(),
        client_secret=os.environ.get("INTUIT_CLIENT_SECRET", "").strip(),
        environment=os.environ.get("INTUIT_ENVIRONMENT", "sandbox").strip() or "sandbox",
        redirect_uri=os.environ.get("INTUIT_REDIRECT_URI", "").strip() or None,
        scope=os.environ.get("INTUIT_SCOPES", "").strip() or DEFAULT_INTUIT_SCOPE,
        minor_version=os.environ.get("INTUIT_MINOR_VERSION", "").strip() or DEFAULT_MINOR_VERSION,
    )


class QuickBooksError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, body: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class QuickBooksAuthError(QuickBooksError):
    pass


@dataclass
class QBOTokenPayload:
    access_token: str
    refresh_token: str
    expires_in: int
    realm_id: str | None = None

    @property
    def expires_at(self) -> datetime:
        return datetime.now(timezone.utc) + timedelta(seconds=self.expires_in)


def build_authorize_url(*, state: str, redirect_uri: str, cfg: IntuitConfig | None = None) -> str:
    cfg = cfg or load_config()
    if not cfg.client_id:
        raise QuickBooksError("INTUIT_CLIENT_ID is not configured")
    redirect = cfg.redirect_uri or redirect_uri
    if not redirect:
        raise QuickBooksError("INTUIT_REDIRECT_URI is not configured")
    params = {
        "client_id": cfg.client_id,
        "response_type": "code",
        "scope": cfg.scope,
        "redirect_uri": redirect,
        "state": state,
    }
    return f"{INTUIT_AUTHORIZE_URL}?{urlencode(params)}"


def _basic_auth_header(cfg: IntuitConfig) -> str:
    raw = f"{cfg.client_id}:{cfg.client_secret}"
    return "Basic " + base64.b64encode(raw.encode("ascii")).decode("ascii")


async def exchange_code(
    *, code: str, realm_id: str | None, redirect_uri: str, cfg: IntuitConfig | None = None
) -> QBOTokenPayload:
    cfg = cfg or load_config()
    redirect = cfg.redirect_uri or redirect_uri
    payload = await _token_request(
        cfg,
        {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect},
        action="exchange",
    )
    payload.realm_id = realm_id
    return payload


async def refresh_token(*, refresh_token: str, cfg: IntuitConfig | None = None) -> QBOTokenPayload:
    cfg = cfg or load_config()
    return await _token_request(
        cfg, {"grant_type": "refresh_token", "refresh_token": refresh_token}, action="refresh"
    )


async def revoke_token(*, token: str, cfg: IntuitConfig | None = None) -> None:
    cfg = cfg or load_config()
    if not cfg.client_id or not cfg.client_secret:
        raise QuickBooksError("Intuit OAuth client credentials not configured")
    headers = {
        "Authorization": _basic_auth_header(cfg),
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    async with _new_async_client() as http:
        resp = await http.post(INTUIT_REVOKE_URL, data={"token": token}, headers=headers)
    if resp.status_code in (400, 401, 403):
        raise QuickBooksAuthError(
            f"QBO OAuth revoke {resp.status_code}",
            status_code=resp.status_code,

        )
    if resp.status_code >= 400:
        raise QuickBooksError(
            f"QBO OAuth revoke failed: {resp.status_code}",
            status_code=resp.status_code,

        )


async def _token_request(
    cfg: IntuitConfig, data: dict[str, str], *, action: str
) -> QBOTokenPayload:
    if not cfg.client_id or not cfg.client_secret:
        raise QuickBooksError("Intuit OAuth client credentials not configured")
    headers = {
        "Authorization": _basic_auth_header(cfg),
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    async with _new_async_client() as http:
        resp = await http.post(INTUIT_TOKEN_URL, data=data, headers=headers)
    if resp.status_code in (400, 401, 403):
        raise QuickBooksAuthError(
            f"QBO OAuth {action} {resp.status_code}",
            status_code=resp.status_code,

        )
    if resp.status_code >= 400:
        raise QuickBooksError(
            f"QBO OAuth {action} failed: {resp.status_code}",
            status_code=resp.status_code,

        )
    body = resp.json() if resp.content else {}
    access = str(body.get("access_token") or "")
    refresh = str(body.get("refresh_token") or "")
    expires_in = int(body.get("expires_in") or 3600)
    if not access or not refresh:
        raise QuickBooksError(
            f"QBO OAuth {action} response missing access/refresh token",
            status_code=resp.status_code,
        )
    return QBOTokenPayload(access_token=access, refresh_token=refresh, expires_in=expires_in)


def _to_cents(value: Any) -> int:
    try:
        return int(round(float(value) * 100))
    except (TypeError, ValueError):
        return 0


def _parse_qbo_datetime(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    try:
        if len(raw) == 10:
            return datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _escape_qbo_literal(value: str) -> str:
    return value.replace("'", "''")


def _normalize_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join((c for c in value if c.isdigit()))
    if not digits:
        return None
    if value.strip().startswith("+"):
        return "+" + digits
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return f"+{digits}"


def project_customer(node: dict[str, Any]) -> dict[str, Any]:
    email = ((node.get("PrimaryEmailAddr") or {}).get("Address") or "") or None
    phone = ((node.get("PrimaryPhone") or {}).get("FreeFormNumber") or "") or None
    return {
        "qbo_customer_id": str(node.get("Id") or ""),
        "first_name": (node.get("GivenName") or None) or None,
        "last_name": (node.get("FamilyName") or None) or None,
        "company_name": (node.get("CompanyName") or None) or None,
        "display_name": (node.get("DisplayName") or None) or None,
        "email": email,
        "phone": phone,
    }


@dataclass
class PaidInvoice:
    invoice_id: str
    paid_cents: int
    occurred_at: datetime | None
    total_cents: int = 0
    balance_cents: int = 0
    doc_number: str | None = None


class QuickBooksClient:
    def __init__(
        self,
        *,
        access_token: str,
        realm_id: str,
        cfg: IntuitConfig | None = None,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self.access_token = access_token
        self.realm_id = realm_id
        self.cfg = cfg or load_config()
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
            "Content-Type": "application/text",
        }

    async def _query(self, sql: str) -> dict[str, Any]:
        url = f"{self.cfg.api_base}/v3/company/{self.realm_id}/query"
        params = {"query": sql, "minorversion": self.cfg.minor_version}
        last_exc: Exception | None = None
        for attempt in range(_RETRY_MAX_ATTEMPTS):
            try:
                async with _new_async_client(self.timeout) as http:
                    resp = await http.get(url, params=params, headers=self._headers())
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt + 1 < _RETRY_MAX_ATTEMPTS:
                    await asyncio.sleep(_RETRY_BACKOFF_SECONDS * 2**attempt)
                    continue
                raise QuickBooksError(f"QBO transport error: {exc}") from exc
            if resp.status_code in (401, 403):
                raise QuickBooksAuthError(
                    f"QBO query {resp.status_code}", status_code=resp.status_code
                )
            if resp.status_code == 429:
                wait = min(float(resp.headers.get("retry-after") or "2"), 30.0)
                await asyncio.sleep(wait)
                if attempt + 1 < _RETRY_MAX_ATTEMPTS:
                    continue
                raise QuickBooksError("QBO rate limited (exhausted retries)", status_code=429)
            if resp.status_code >= 500 and attempt + 1 < _RETRY_MAX_ATTEMPTS:
                await asyncio.sleep(_RETRY_BACKOFF_SECONDS * 2**attempt)
                continue
            if resp.status_code >= 400:
                raise QuickBooksError(
                    f"QBO query HTTP {resp.status_code}",
                    status_code=resp.status_code,

                )
            try:
                payload = resp.json()
            except ValueError as exc:
                raise QuickBooksError("QBO non-JSON response") from exc
            return dict(payload.get("QueryResponse") or {})
        raise QuickBooksError(f"QBO query exhausted retries: {last_exc}")

    async def get_company_name(self) -> str | None:
        try:
            url = f"{self.cfg.api_base}/v3/company/{self.realm_id}/companyinfo/{self.realm_id}"
            params = {"minorversion": self.cfg.minor_version}
            async with _new_async_client(self.timeout) as http:
                resp = await http.get(url, params=params, headers=self._headers())
            if resp.status_code == 200:
                info = (resp.json() or {}).get("CompanyInfo") or {}
                return str(info.get("CompanyName") or "") or None
        except (httpx.RequestError, ValueError):
            pass
        return None

    async def query_customers(
        self, *, updated_after: datetime | None, start_position: int = 1, max_results: int = 100
    ) -> list[dict[str, Any]]:
        where = "WHERE Active IN (true, false)"
        if updated_after:
            ts = updated_after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
            ts = ts[:-2] + ":" + ts[-2:] if len(ts) >= 5 else ts
            where = f"WHERE Metadata.LastUpdatedTime >= '{_escape_qbo_literal(ts)}'"
        sql = f"SELECT * FROM Customer {where} ORDER BY Metadata.LastUpdatedTime STARTPOSITION {start_position} MAXRESULTS {max_results}"
        block = await self._query(sql)
        return list(block.get("Customer") or [])

    async def get_paid_invoices(self, *, customer_id: str) -> list[PaidInvoice]:
        out: list[PaidInvoice] = []
        start = 1
        page_size = 100
        cust = _escape_qbo_literal(customer_id)
        for _page in range(5):
            sql = f"SELECT * FROM Invoice WHERE CustomerRef = '{cust}' STARTPOSITION {start} MAXRESULTS {page_size}"
            block = await self._query(sql)
            invoices = list(block.get("Invoice") or [])
            for inv in invoices:
                total = float(inv.get("TotalAmt") or 0)
                balance = float(inv.get("Balance") or 0)
                paid = total - balance
                if paid > 0:
                    out.append(
                        PaidInvoice(
                            invoice_id=str(inv.get("Id") or ""),
                            paid_cents=_to_cents(paid),
                            occurred_at=_parse_qbo_datetime(inv.get("TxnDate")),
                            total_cents=_to_cents(total),
                            balance_cents=_to_cents(balance),
                            doc_number=inv.get("DocNumber") or None,
                        )
                    )
            if len(invoices) < page_size:
                break
            start += page_size
        return out

    async def get_paid_invoice_aggregate(
        self, *, customer_id: str
    ) -> tuple[int, bool, datetime | None]:
        invoices = await self.get_paid_invoices(customer_id=customer_id)
        total_paid_cents = sum((inv.paid_cents for inv in invoices))
        has_paid = bool(invoices)
        first_paid_at: datetime | None = None
        for inv in invoices:
            if inv.occurred_at and (first_paid_at is None or inv.occurred_at < first_paid_at):
                first_paid_at = inv.occurred_at
        return (total_paid_cents, has_paid, first_paid_at)
