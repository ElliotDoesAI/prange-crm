from __future__ import annotations
import asyncio
import json
import logging
import os
import urllib.parse
import uuid
from datetime import date, datetime, timezone
from typing import Any
import httpx
from sqlalchemy import select
from src.connectors.base import Connector, ConnectorError, SyncResult, TokenBundle
from src.core.models.crm import Contact, Opportunity, Pipeline, Stage

logger = logging.getLogger(__name__)
JOBBER_AUTHORIZE_URL = "https://api.getjobber.com/api/oauth/authorize"
JOBBER_TOKEN_URL = "https://api.getjobber.com/api/oauth/token"
JOBBER_GRAPHQL_URL = "https://api.getjobber.com/api/graphql"
JOBBER_GRAPHQL_VERSION = "2026-03-10"
_TIMEOUT = httpx.Timeout(30.0)
JOBBER_SCOPES: tuple[str, ...] = (
    "read_clients",
    "write_clients",
    "read_requests",
    "write_requests",
    "read_quotes",
    "write_quotes",
    "read_jobs",
    "write_jobs",
    "read_scheduled_items",
    "write_scheduled_items",
    "read_invoices",
    "write_invoices",
    "read_jobber_payments",
    "write_jobber_payments",
    "read_users",
    "write_users",
    "read_expenses",
    "write_expenses",
    "read_time_sheets",
    "write_time_sheets",
    "read_visits",
    "write_visits",
    "read_notes",
    "write_notes",
    "read_equipment",
    "write_equipment",
    "read_properties",
    "write_properties",
    "read_products_and_services",
    "write_products_and_services",
    "read_payouts",
    "read_payment_records",
    "write_payment_records",
)


def _scopes() -> str:
    return (os.environ.get("JOBBER_SCOPES") or "").strip()


def _norm_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join((c for c in raw if c.isdigit() or c == "+"))
    if digits and (not digits.startswith("+")) and (len(digits) == 10):
        digits = "+1" + digits
    return digits or None


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


class JobberConnector(Connector):
    provider = "jobber"
    supports_remote_revoke = False

    @staticmethod
    def _client_id() -> str:
        cid = os.environ.get("JOBBER_CLIENT_ID", "").strip()
        if not cid:
            raise ConnectorError("JOBBER_CLIENT_ID is not configured")
        return cid

    @staticmethod
    def _client_secret() -> str:
        sec = os.environ.get("JOBBER_CLIENT_SECRET", "").strip()
        if not sec:
            raise ConnectorError("JOBBER_CLIENT_SECRET is not configured")
        return sec

    @staticmethod
    def _redirect_uri(fallback: str | None = None) -> str:
        env = os.environ.get("JOBBER_REDIRECT_URI", "").strip()
        if env:
            return env
        if fallback:
            return fallback
        raise ConnectorError("JOBBER_REDIRECT_URI is not configured")

    def authorize_url(self, *, redirect_uri: str, state: str) -> str:
        params = {
            "response_type": "code",
            "client_id": self._client_id(),
            "redirect_uri": self._redirect_uri(redirect_uri),
            "state": state,
        }
        scope = _scopes()
        if scope:
            params["scope"] = scope
        return f"{JOBBER_AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"

    async def exchange_code(
        self, *, code: str, redirect_uri: str, realm_id: str | None = None
    ) -> TokenBundle:
        _ = realm_id
        form = {
            "client_id": self._client_id(),
            "client_secret": self._client_secret(),
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._redirect_uri(redirect_uri),
        }
        bundle = await self._token_request(form)
        acct_id, acct_name = await self._fetch_account(bundle.access_token)
        if acct_id:
            bundle.external_account_id = acct_id
        bundle.meta = {"account_name": acct_name} if acct_name else None
        await self.save_tokens(bundle)
        return bundle

    async def _ping(self, access_token: str) -> str:
        acct_id, acct_name = await self._fetch_account(access_token)
        return acct_name or acct_id or "ok"

    async def refresh(self) -> str:
        acct = await self.require_account()
        if not acct.refresh_token:
            raise ConnectorError("jobber account has no refresh token; reconnect")
        form = {
            "client_id": self._client_id(),
            "client_secret": self._client_secret(),
            "grant_type": "refresh_token",
            "refresh_token": acct.refresh_token,
        }
        bundle = await self._token_request(form)
        await self.save_tokens(bundle)
        try:
            await self.db.commit()
        except Exception:
            pass
        return bundle.access_token

    async def _token_request(self, form: dict[str, str]) -> TokenBundle:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.post(
                JOBBER_TOKEN_URL,
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        if resp.status_code >= 400:
            raise ConnectorError(
                f"jobber.provider_error status={resp.status_code}"
            )
        data = resp.json()
        access = data.get("access_token")
        if not access:
            raise ConnectorError("jobber token response missing access_token")
        return TokenBundle(
            access_token=access,
            refresh_token=data.get("refresh_token"),
            expires_in=data.get("expires_in"),
            scope=data.get("scope"),
        )

    async def _gql(self, access_token: str, query: str) -> dict[str, Any]:
        for attempt in range(5):
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                resp = await http.post(
                    JOBBER_GRAPHQL_URL,
                    json={"query": query},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                        "X-JOBBER-GRAPHQL-VERSION": JOBBER_GRAPHQL_VERSION,
                    },
                )
            if resp.status_code >= 400:
                raise ConnectorError(f"jobber.provider_error status={resp.status_code}")
            body = resp.json()
            errs = body.get("errors") or []
            if errs:
                throttled = any(
                    ((e.get("extensions") or {}).get("code") == "THROTTLED" for e in errs)
                )
                if throttled and attempt < 4:
                    await asyncio.sleep(2 + attempt * 3)
                    continue
                raise ConnectorError("jobber graphql errors")
            ts = ((body.get("extensions") or {}).get("cost") or {}).get("throttleStatus") or {}
            avail, rate = (ts.get("currentlyAvailable"), ts.get("restoreRate") or 500)
            if isinstance(avail, (int, float)) and avail < 2000:
                await asyncio.sleep(min(5.0, (2000 - avail) / max(rate, 1)))
            return body.get("data") or {}
        raise ConnectorError("jobber graphql throttled after retries")

    async def _fetch_account(self, access_token: str) -> tuple[str, str]:
        try:
            data = await self._gql(access_token, "query { account { id name } }")
        except ConnectorError:
            return ("", "")
        acct = data.get("account") or {}
        return (acct.get("id") or "", acct.get("name") or "")

    async def sync(self) -> SyncResult:
        acct = await self.require_account()
        token = acct.access_token or await self.refresh()
        try:
            return await self._run_sync(token)
        except ConnectorError as exc:
            if "http_401" in str(exc):
                token = await self.refresh()
                return await self._run_sync(token)
            raise

    async def _run_sync(self, token: str) -> SyncResult:
        result = SyncResult(provider=self.provider)
        contact_by_email: dict[str, Contact] = {}
        contact_by_phone: dict[str, Contact] = {}
        pages = await self._sync_clients(token, result, contact_by_email, contact_by_phone)
        pages += await self._sync_jobs(token, result, contact_by_email, contact_by_phone)
        pages += await self._sync_quotes(token, result, contact_by_email, contact_by_phone)
        pages += await self._sync_paid_invoices(token, result, contact_by_email, contact_by_phone)
        result.pages = pages
        await self.update_meta(
            {"last_sync_at": datetime.now(timezone.utc).isoformat(), "last_sync": result.as_dict()}
        )
        return result

    async def reconcile(self) -> SyncResult:
        result = await self.sync()
        await self.update_meta({"last_reconcile_at": datetime.now(timezone.utc).isoformat()})
        return result

    async def _upsert_contact(
        self,
        *,
        first: str | None,
        last: str | None,
        email: str | None,
        phone: str | None,
        company: str | None,
        contact_by_email: dict[str, Contact],
        contact_by_phone: dict[str, Contact],
    ) -> Contact | None:
        phone = _norm_phone(phone)
        ekey = (email or "").strip().lower() or None
        if not phone and (not ekey):
            return None
        if ekey and ekey in contact_by_email:
            return contact_by_email[ekey]
        if phone and phone in contact_by_phone:
            return contact_by_phone[phone]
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
        if existing is None:
            existing = Contact(
                org_id=self.org_id,
                first_name=first,
                last_name=last,
                email=ekey,
                phone=phone,
                company=company,
                source="jobber",
                **{"created_by": "system", "updated_by": "system"}
                if hasattr(Contact, "created_by")
                else {},
            )
            self.db.add(existing)
            await self.db.flush()
        else:
            existing.first_name = existing.first_name or first
            existing.last_name = existing.last_name or last
            existing.email = existing.email or ekey
            existing.company = existing.company or company
        if ekey:
            contact_by_email[ekey] = existing
        if phone:
            contact_by_phone[phone] = existing
        return existing

    async def _sync_clients(
        self,
        token: str,
        result: SyncResult,
        contact_by_email: dict[str, Contact],
        contact_by_phone: dict[str, Contact],
    ) -> int:
        cursor: str | None = None
        pages = 0
        for _ in range(50):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f"query {{\n                  clients(first: 100{after}) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{\n                      id firstName lastName companyName\n                      emails {{ address }}\n                      phones {{ number }}\n                    }}\n                  }}\n                }}",
            )
            conn = data.get("clients") or {}
            for n in conn.get("nodes") or []:
                emails = n.get("emails") or []
                phones = n.get("phones") or []
                contact = await self._upsert_contact(
                    first=n.get("firstName"),
                    last=n.get("lastName"),
                    email=(emails[0] or {}).get("address") if emails else None,
                    phone=(phones[0] or {}).get("number") if phones else None,
                    company=n.get("companyName"),
                    contact_by_email=contact_by_email,
                    contact_by_phone=contact_by_phone,
                )
                if contact is not None:
                    result.contacts_upserted += 1
            pages += 1
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return pages

    async def upsert_contact_from_block(self, block: dict[str, Any]) -> Contact | None:
        return await self._upsert_contact(
            first=block.get("first"),
            last=block.get("last"),
            email=block.get("email"),
            phone=block.get("phone"),
            company=block.get("company"),
            contact_by_email={},
            contact_by_phone={},
        )

    async def upsert_opportunity(
        self,
        *,
        contact_id: uuid.UUID,
        external_id: str,
        title: str,
        value: float | None,
        status: str = "open",
    ) -> Opportunity | None:
        existing = (
            (
                await self.db.execute(
                    select(Opportunity).where(
                        Opportunity.org_id == self.org_id,
                        Opportunity.external_source == self.provider,
                        Opportunity.external_id == external_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            existing.title = title or existing.title
            if value is not None:
                existing.value = value
            existing.status = status or existing.status
            if existing.contact_id is None:
                existing.contact_id = contact_id
            await self.db.flush()
            return existing
        stage_pair = await self._default_stage()
        if stage_pair is None:
            return None
        pipeline, stage = stage_pair
        opp = Opportunity(
            org_id=self.org_id,
            contact_id=contact_id,
            pipeline_id=pipeline.id,
            stage_id=stage.id,
            title=title,
            value=value,
            status=status,
            external_id=external_id,
            external_source=self.provider,
            **{"created_by": "system", "updated_by": "system"}
            if hasattr(Opportunity, "created_by")
            else {},
        )
        self.db.add(opp)
        await self.db.flush()
        return opp

    async def _default_stage(self) -> tuple[Pipeline, Stage] | None:
        pipeline = (
            (
                await self.db.execute(
                    select(Pipeline)
                    .where(Pipeline.org_id == self.org_id)
                    .order_by(Pipeline.is_default.desc(), Pipeline.created_at)
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
        if pipeline is None:
            return None
        stage = (
            (
                await self.db.execute(
                    select(Stage)
                    .where(Stage.pipeline_id == pipeline.id)
                    .order_by(Stage.position)
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
        if stage is None:
            return None
        return (pipeline, stage)

    async def _sync_jobs(
        self,
        token: str,
        result: SyncResult,
        contact_by_email: dict[str, Contact],
        contact_by_phone: dict[str, Contact],
    ) -> int:
        from src.services.timeline import record

        cursor: str | None = None
        pages = 0
        for _ in range(50):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f"query {{\n                  jobs(first: 100{after}) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{\n                      id jobNumber title jobStatus total createdAt\n                      client {{\n                        firstName lastName companyName\n                        emails {{ address }}\n                        phones {{ number }}\n                      }}\n                    }}\n                  }}\n                }}",
            )
            conn = data.get("jobs") or {}
            for n in conn.get("nodes") or []:
                client = n.get("client") or {}
                emails = client.get("emails") or []
                phones = client.get("phones") or []
                contact = await self._upsert_contact(
                    first=client.get("firstName"),
                    last=client.get("lastName"),
                    email=(emails[0] or {}).get("address") if emails else None,
                    phone=(phones[0] or {}).get("number") if phones else None,
                    company=client.get("companyName"),
                    contact_by_email=contact_by_email,
                    contact_by_phone=contact_by_phone,
                )
                if contact is None:
                    continue
                total = _to_float(n.get("total"))
                job_no = n.get("jobNumber")
                title = n.get("title") or (f"Jobber Job #{job_no}" if job_no else "Jobber Job")
                opp = await self.upsert_opportunity(
                    contact_id=contact.id,
                    external_id=n.get("id"),
                    title=title,
                    value=total,
                    status="open",
                )
                if opp is not None:
                    result.opportunities_upserted += 1
                await record(
                    self.db,
                    org_id=self.org_id,
                    contact_id=contact.id,
                    kind="note",
                    body=f"Jobber job synced: {title}",
                    actor="system",
                    meta={
                        "connector": "jobber",
                        "jobber_job_id": n.get("id"),
                        "job_number": job_no,
                        "status": (n.get("jobStatus") or "").lower(),
                        "amount": total,
                        "created_at": n.get("createdAt"),
                    },
                )
                result.activities_recorded += 1
            pages += 1
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return pages

    async def _sync_quotes(
        self,
        token: str,
        result: SyncResult,
        contact_by_email: dict[str, Contact],
        contact_by_phone: dict[str, Contact],
    ) -> int:
        from src.services.timeline import record

        def _quote_status(qs: str | None) -> str:
            s = (qs or "").lower()
            if s in ("approved", "converted"):
                return "won"
            if s == "archived":
                return "lost"
            return "open"

        cursor: str | None = None
        pages = 0
        for _ in range(50):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f"query {{\n                  quotes(first: 100{after}) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{\n                      id quoteNumber quoteStatus amounts {{ total }} createdAt\n                      client {{\n                        firstName lastName companyName\n                        emails {{ address }}\n                        phones {{ number }}\n                      }}\n                    }}\n                  }}\n                }}",
            )
            conn = data.get("quotes") or {}
            for n in conn.get("nodes") or []:
                client = n.get("client") or {}
                emails = client.get("emails") or []
                phones = client.get("phones") or []
                contact = await self._upsert_contact(
                    first=client.get("firstName"),
                    last=client.get("lastName"),
                    email=(emails[0] or {}).get("address") if emails else None,
                    phone=(phones[0] or {}).get("number") if phones else None,
                    company=client.get("companyName"),
                    contact_by_email=contact_by_email,
                    contact_by_phone=contact_by_phone,
                )
                if contact is None:
                    continue
                amounts = n.get("amounts") or {}
                total = _to_float(amounts.get("total"))
                q_no = n.get("quoteNumber")
                title = f"Jobber Quote #{q_no}" if q_no else "Jobber Quote"
                status = _quote_status(n.get("quoteStatus"))
                opp = await self.upsert_opportunity(
                    contact_id=contact.id,
                    external_id=n.get("id"),
                    title=title,
                    value=total,
                    status=status,
                )
                if opp is not None:
                    result.opportunities_upserted += 1
                await record(
                    self.db,
                    org_id=self.org_id,
                    contact_id=contact.id,
                    kind="note",
                    body=f"Jobber quote synced: {title}",
                    actor="system",
                    meta={
                        "connector": "jobber",
                        "jobber_quote_id": n.get("id"),
                        "quote_number": q_no,
                        "status": (n.get("quoteStatus") or "").lower(),
                        "amount": total,
                        "created_at": n.get("createdAt"),
                    },
                )
                result.activities_recorded += 1
            pages += 1
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return pages

    async def _sync_paid_invoices(
        self,
        token: str,
        result: SyncResult,
        contact_by_email: dict[str, Contact],
        contact_by_phone: dict[str, Contact],
    ) -> int:
        from src.services.timeline import record

        cursor: str | None = None
        pages = 0
        for _ in range(50):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f"query {{\n                  invoices(first: 100{after}) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{\n                      id invoiceNumber invoiceStatus total createdAt\n                      client {{\n                        firstName lastName companyName\n                        emails {{ address }}\n                        phones {{ number }}\n                      }}\n                    }}\n                  }}\n                }}",
            )
            conn = data.get("invoices") or {}
            for n in conn.get("nodes") or []:
                if (n.get("invoiceStatus") or "").lower() != "paid":
                    continue
                client = n.get("client") or {}
                emails = client.get("emails") or []
                phones = client.get("phones") or []
                contact = await self._upsert_contact(
                    first=client.get("firstName"),
                    last=client.get("lastName"),
                    email=(emails[0] or {}).get("address") if emails else None,
                    phone=(phones[0] or {}).get("number") if phones else None,
                    company=client.get("companyName"),
                    contact_by_email=contact_by_email,
                    contact_by_phone=contact_by_phone,
                )
                if contact is None:
                    continue
                amount = _to_float(n.get("total"))
                inv_no = n.get("invoiceNumber")
                result.revenue_total += amount
                from src.connectors.jobber_webhook import revenue_origin, upsert_revenue

                await upsert_revenue(
                    self.db,
                    org_id=self.org_id,
                    external_id=n.get("id"),
                    kind="invoice",
                    contact_id=contact.id,
                    amount=amount,
                    occurred_at=_parse_ts(n.get("createdAt")),
                    meta={"invoice_number": inv_no, "status": "paid"},
                    origin=revenue_origin(contact),
                )
                await record(
                    self.db,
                    org_id=self.org_id,
                    contact_id=contact.id,
                    kind="note",
                    body=f"Jobber paid invoice"
                    + (f" #{inv_no}" if inv_no else "")
                    + f" - ${amount:,.2f}",
                    actor="system",
                    meta={
                        "connector": "jobber",
                        "revenue": True,
                        "jobber_invoice_id": n.get("id"),
                        "invoice_number": inv_no,
                        "amount": amount,
                        "currency": "usd",
                        "status": "paid",
                        "created_at": n.get("createdAt"),
                    },
                )
                result.activities_recorded += 1
            pages += 1
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return pages

    async def fetch_visits(
        self, token: str, range_start: date, range_end: date, *, page_cap: int = 20
    ) -> list[dict[str, Any]]:
        after_iso = datetime.combine(
            range_start, datetime.min.time(), tzinfo=timezone.utc
        ).isoformat()
        before_iso = datetime.combine(
            range_end, datetime.max.time(), tzinfo=timezone.utc
        ).isoformat()
        out: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(page_cap):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f'query {{\n                  visits(\n                    first: 100{after},\n                    filter: {{ startAt: {{ after: "{_gql_lit(after_iso)}", before: "{_gql_lit(before_iso)}" }} }},\n                    sort: [{{ key: START_AT, direction: ASCENDING }}]\n                  ) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{\n                      id title startAt endAt allDay duration visitStatus\n                      client {{ id firstName lastName companyName }}\n                    }}\n                  }}\n                }}',
            )
            conn = data.get("visits") or {}
            for n in conn.get("nodes") or []:
                out.append(_norm_visit(n))
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return out

    async def _fetch_visit_busy_rows(
        self, token: str, range_start: date, range_end: date, *, page_cap: int = 20
    ) -> list[dict[str, Any]]:
        after_iso = datetime.combine(
            range_start, datetime.min.time(), tzinfo=timezone.utc
        ).isoformat()
        before_iso = datetime.combine(
            range_end, datetime.max.time(), tzinfo=timezone.utc
        ).isoformat()
        out: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(page_cap):
            after = f', after: "{_gql_lit(cursor)}"' if cursor else ""
            data = await self._gql(
                token,
                f'query {{\n                  visits(\n                    first: 100{after},\n                    filter: {{ startAt: {{ after: "{_gql_lit(after_iso)}", before: "{_gql_lit(before_iso)}" }} }},\n                    sort: [{{ key: START_AT, direction: ASCENDING }}]\n                  ) {{\n                    pageInfo {{ hasNextPage endCursor }}\n                    nodes {{ id startAt endAt allDay visitStatus }}\n                  }}\n                }}',
            )
            conn = data.get("visits") or {}
            for n in conn.get("nodes") or []:
                out.append(
                    {
                        "start_at": _parse_ts(n.get("startAt")),
                        "end_at": _parse_ts(n.get("endAt")),
                        "all_day": bool(n.get("allDay")),
                        "status": (n.get("visitStatus") or "").upper(),
                    }
                )
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
            if not cursor:
                break
        return out

    async def busy_intervals(
        self, range_start: date, range_end: date
    ) -> list[tuple[datetime, datetime]]:
        acct = await self.load_account()
        if acct is None or not acct.access_token:
            return []
        include_all_day = bool((acct.meta or {}).get("busy_include_all_day"))
        token = acct.access_token
        try:
            rows = await self._fetch_visit_busy_rows(token, range_start, range_end)
        except ConnectorError as exc:
            if "http_401" not in str(exc):
                return []
            try:
                token = await self.refresh()
                rows = await self._fetch_visit_busy_rows(token, range_start, range_end)
            except Exception:
                return []
        except Exception:
            return []
        out: list[tuple[datetime, datetime]] = []
        for v in rows:
            if v["status"] in ("CANCELLED", "CANCELED"):
                continue
            if v["all_day"] and (not include_all_day):
                continue
            s, e = (v["start_at"], v["end_at"])
            if s and e and (e > s):
                out.append((s, e))
        return out

    async def create_visit(
        self,
        token: str,
        *,
        job_id: str,
        start_utc: datetime,
        end_utc: datetime,
        title: str,
        instructions: str | None = None,
    ) -> dict[str, Any]:
        instr = f', instructions: "{_gql_lit(instructions)}"' if instructions else ""
        mutation = f'''mutation {{\n          visitCreate(jobId: "{_gql_lit(job_id)}", input: {{ visits: [{{\n            title: "{_gql_lit(title) or "CRM booking"}"{instr}\n            schedule: {_schedule_block(start_utc, end_utc)}\n          }}] }}) {{\n            createdVisits {{ id title startAt endAt allDay }}\n            userErrors {{ message }}\n          }}\n        }}'''
        data = await self._gql(token, mutation)
        payload = data.get("visitCreate") or {}
        errs = payload.get("userErrors") or []
        if errs:
            raise ConnectorError("jobber visitCreate userErrors")
        created = payload.get("createdVisits") or []
        return created[0] if created else {}

    async def edit_visit_schedule(
        self, token: str, *, visit_id: str, start_utc: datetime, end_utc: datetime
    ) -> bool:
        mutation = f'mutation {{\n          visitEditSchedule(id: "{_gql_lit(visit_id)}", input: {{\n            schedule: {_schedule_block(start_utc, end_utc)}\n          }}) {{ userErrors {{ message }} }}\n        }}'
        data = await self._gql(token, mutation)
        errs = (data.get("visitEditSchedule") or {}).get("userErrors") or []
        if errs:
            raise ConnectorError("jobber visitEditSchedule userErrors")
        return True

    async def delete_visit(self, token: str, *, visit_id: str) -> bool:
        mutation = (
            f'mutation {{ visitDelete(visitIds: ["{_gql_lit(visit_id)}"]) {{ userErrors {{ message }} }} }}'
        )
        data = await self._gql(token, mutation)
        errs = (data.get("visitDelete") or {}).get("userErrors") or []
        if errs:
            raise ConnectorError("jobber visitDelete userErrors")
        return True


def _gql_lit(s: str | None) -> str:
    return json.dumps(s or "")[1:-1]


def _schedule_block(start_utc: datetime, end_utc: datetime) -> str:

    def _ldt(dt: datetime) -> str:
        d = dt.astimezone(timezone.utc)
        return f'''{{ date: "{d.strftime("%Y-%m-%d")}", time: "{d.strftime("%H:%M:%S")}", timezone: "UTC" }}'''

    return f"{{ startAt: {_ldt(start_utc)}, endAt: {_ldt(end_utc)}, notifyTeam: false }}"


def _norm_visit(n: dict[str, Any]) -> dict[str, Any]:
    cl = n.get("client") or {}
    au = (n.get("assignedUsers") or {}).get("nodes") or []
    name = (
        cl.get("companyName")
        or " ".join(filter(None, [cl.get("firstName"), cl.get("lastName")])).strip()
    )
    return {
        "id": n.get("id"),
        "title": n.get("title"),
        "start_at": _parse_ts(n.get("startAt")),
        "end_at": _parse_ts(n.get("endAt")),
        "all_day": bool(n.get("allDay")),
        "status": (n.get("visitStatus") or "").upper(),
        "client_id": cl.get("id"),
        "client_name": name or None,
        "assigned_user_ids": [u.get("id") for u in au if u.get("id")],
    }


def _to_float(raw: Any) -> float:
    if raw is None:
        return 0.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0
