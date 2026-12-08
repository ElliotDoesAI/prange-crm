from __future__ import annotations
import logging
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
_send_authority: ContextVar[dict[str, Any] | None] = ContextVar("send_authority", default=None)


class ActionGrantRefused(Exception):
    reason = "action_grant"

    def __init__(
        self,
        *,
        refusal_code: str,
        grant_id: uuid.UUID | None,
        action_class: int,
        kind: str,
        policy_version: str | None,
    ) -> None:
        self.refusal_code = refusal_code
        self.grant_id = grant_id
        self.action_class = action_class
        self.kind = kind
        self.policy_version = policy_version
        super().__init__(
            f"action_grant refused code={refusal_code} class={action_class} kind={kind}"
        )


def current_authority_sessionmaker(db: Any) -> Any:
    from src.core.database import get_async_session_factory

    info = getattr(getattr(db, "sync_session", None), "info", None) or {}
    org_id = info.get("rls_org_id")
    return get_async_session_factory(rls_org_id=org_id)


def push_send_authority_context(
    *,
    org_id: uuid.UUID,
    sessionmaker: Any,
    action_class: int = 2,
    kind: str = "sms",
    principal: str | None = None,
    location_id: str | None = None,
    destination: str | None = None,
    grant_id: uuid.UUID | None = None,
    policy_version: str | None = None,
) -> Any:
    return _send_authority.set(
        {
            "org_id": org_id,
            "sessionmaker": sessionmaker,
            "action_class": action_class,
            "kind": kind,
            "principal": principal,
            "location_id": location_id,
            "destination": destination,
            "grant_id": grant_id,
            "policy_version": policy_version,
        }
    )


def pop_send_authority_context(token: Any) -> None:
    _send_authority.reset(token)


def touch_send_authority(**fields: Any) -> None:
    cur = _send_authority.get()
    if isinstance(cur, dict):
        cur.update({k: v for k, v in fields.items() if v is not None})


def _stamp_authority(payload: dict, receipt: Any = None) -> dict:
    binding = _send_authority.get()
    if binding is None:
        payload["authority"] = "unattributed"
        return payload
    payload["authority"] = "grant"
    grant_id = None
    policy_version = None
    if receipt is not None:
        grant_id = getattr(receipt, "grant_id", None)
        policy_version = getattr(receipt, "policy_version", None)
    if grant_id is None:
        grant_id = binding.get("grant_id")
    if policy_version is None:
        policy_version = binding.get("policy_version")
    if grant_id is not None:
        payload["grant_id"] = str(grant_id)
    if policy_version is not None:
        payload["policy_version"] = policy_version
    return payload


async def _revalidate_at_boundary(*, location_id: str, to: str) -> Any:
    binding = _send_authority.get()
    if not binding:
        return None
    try:
        from src.services.authority import AuthorityContext, revalidate_at_boundary
    except ImportError:
        return None
    ctx = AuthorityContext(
        org_id=binding["org_id"],
        sessionmaker=binding.get("sessionmaker"),
        action_class=int(binding.get("action_class") or 2),
        kind=str(binding.get("kind") or "sms"),
        location_id=location_id,
        grant_id=binding.get("grant_id"),
        principal=binding.get("principal"),
        destination=to,
    )
    try:
        return await revalidate_at_boundary(ctx)
    except ActionGrantRefused:
        raise
    except Exception as exc:
        if (
            getattr(exc, "reason", None) == "action_grant"
            or type(exc).__name__ == "ActionGrantRefused"
        ):
            raise ActionGrantRefused(
                refusal_code=getattr(exc, "refusal_code", "no_grant"),
                grant_id=getattr(exc, "grant_id", None),
                action_class=int(getattr(exc, "action_class", 2) or 2),
                kind=str(getattr(exc, "kind", None) or "sms"),
                policy_version=getattr(exc, "policy_version", None),
            ) from exc
        raise


async def send_sms(
    *,
    db=None,
    location_id: str,
    to: str,
    body: str,
    from_number: str | None = None,
    media_urls: list[str] | None = None,
    webchat_thread=None,
    booking_id=None,
) -> dict:
    from sqlalchemy import select
    from src.core.models.crm import Contact, Tenant
    from src.services.suppression import messaging_allowed

    if db is None:
        raise ValueError("An organization-scoped session is required")
    rows = await db.execute(
        select(Tenant, Contact)
        .join(Contact, Contact.org_id == Tenant.org_id)
        .where(Tenant.location_id == location_id, Contact.phone == to)
        .limit(2)
    )
    matches = rows.all()
    if len(matches) != 1 or not await messaging_allowed(
        db, *matches[0], "sms", webchat_thread=webchat_thread, booking_id=booking_id
    ):
        raise ValueError("SMS consent is required")
    base = (settings.telephony_base_url or "").rstrip("/")
    secret = settings.telephony_shared_secret or ""
    if not base or not secret:
        raise ValueError("SMS delivery is not configured")
    payload = {"location_id": location_id, "to": to, "body": body, "from": from_number}
    if media_urls:
        payload["media_urls"] = [u for u in media_urls if u]
    headers = {"X-CRM-Secret": secret} if secret else {}
    url = f"{base}/sms/send"
    receipt = await _revalidate_at_boundary(location_id=location_id, to=to)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(url, json=payload, headers=headers)
        if not resp.is_success:
            logger.warning("telephony.http status=%s", resp.status_code)
            detail = ""
            try:
                error_body = resp.json() if resp.content else {}
                if isinstance(error_body, dict):
                    detail = str(error_body.get("detail") or "")
            except ValueError:
                pass
            if resp.status_code == 503 and detail == "DNC verification unavailable":
                return _stamp_authority(
                    {
                        "status": "failed",
                        "retryable": True,
                        "reason": "dnc_verification_unavailable",
                    },
                    receipt,
                )
            return _stamp_authority({"status": "failed"}, receipt)
        data = resp.json() if resp.content else {}
        message_id = data.get("provider_message_id") or data.get("message_id")
        if not isinstance(message_id, str) or not message_id.strip():
            return _stamp_authority({"status": "failed"}, receipt)
        return _stamp_authority(
            {
                "status": "sent",
                "provider_message_id": message_id.strip(),
            },
            receipt,
        )
    except ActionGrantRefused:
        raise
    except Exception as exc:
        logger.warning("telephony.send_sms.error %s", type(exc).__name__)
        return _stamp_authority({"status": "failed"}, receipt)
