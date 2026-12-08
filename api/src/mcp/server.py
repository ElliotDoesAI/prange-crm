from __future__ import annotations
import base64
import json
import os
from typing import Any
import httpx


_tools = []


def tool(fn):
    _tools.append(fn)
    return fn


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _truthy(value: str) -> bool:
    return value.lower() in ("1", "true", "yes", "on")


def api_base() -> str:
    return _env("CRM_MCP_API_BASE", "https://example.com/api/v1").rstrip("/")


def default_org_id() -> str:
    return _env("CRM_MCP_ORG_ID")


def actor_label() -> str:
    return _env("CRM_MCP_ACTOR", "api:mcp")


def sends_allowed() -> bool:
    return _truthy(_env("CRM_MCP_ALLOW_SENDS"))


def _timeout() -> float:
    try:
        return float(_env("CRM_MCP_TIMEOUT", "30"))
    except ValueError:
        return 30.0


_auth: dict[str, Any] = {"access": None, "refresh": None, "loaded": False}


def _load_auth() -> None:
    if not _auth["loaded"]:
        _auth["access"] = _env("CRM_MCP_BEARER_TOKEN") or None
        _auth["refresh"] = _env("CRM_MCP_REFRESH_TOKEN") or None
        _auth["loaded"] = True


def _access_token() -> str | None:
    _load_auth()
    return _auth["access"]


def _supabase() -> tuple[str, str]:
    return (_env("CRM_MCP_SUPABASE_URL"), _env("CRM_MCP_SUPABASE_ANON_KEY"))


async def _refresh_access() -> bool:
    _load_auth()
    su, anon = _supabase()
    rt = _auth["refresh"]
    if su and anon and rt:
        try:
            async with httpx.AsyncClient(timeout=_timeout()) as client:
                r = await client.post(
                    f"{su.rstrip('/')}/auth/v1/token?grant_type=refresh_token",
                    headers={"apikey": anon, "Content-Type": "application/json"},
                    json={"refresh_token": rt},
                )
            if r.status_code == 200 and r.json().get("access_token"):
                data = r.json()
                _auth["access"] = data["access_token"]
                _auth["refresh"] = data.get("refresh_token") or _auth["refresh"]
                return True
        except httpx.HTTPError:
            pass
    return await _password_grant()


async def _password_grant() -> bool:
    su, anon = _supabase()
    email, password = (_env("CRM_MCP_EMAIL"), _env("CRM_MCP_PASSWORD"))
    if not (su and anon and email and password):
        return False
    try:
        async with httpx.AsyncClient(timeout=_timeout()) as client:
            r = await client.post(
                f"{su.rstrip('/')}/auth/v1/token?grant_type=password",
                headers={"apikey": anon, "Content-Type": "application/json"},
                json={"email": email, "password": password},
            )
        if r.status_code == 200 and r.json().get("access_token"):
            data = r.json()
            _auth["access"] = data["access_token"]
            _auth["refresh"] = data.get("refresh_token") or _auth["refresh"]
            return True
    except httpx.HTTPError:
        pass
    return False


async def _ensure_auth() -> None:
    _load_auth()
    if not _auth["access"]:
        await _refresh_access()


def _headers(
    org_id: str | None, *, write: bool = False, attach_secret: bool = True
) -> dict[str, str]:
    headers: dict[str, str] = {"Accept": "application/json"}
    token = _access_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if attach_secret:
        secret = _env("CRM_MCP_SERVICE_SECRET")
        if secret:
            headers["X-CRM-Secret"] = secret
    oid = (org_id or default_org_id()).strip()
    if oid:
        headers["X-Org-Id"] = oid
    if write:
        headers["X-Actor"] = actor_label()
    return headers


CALLER_GENERIC = "generic"
CALLER_NAMED = "named"
_CRM_REQUEST_ALLOWED_METHODS: tuple[str, ...] = ("GET",)
_CRM_REQUEST_ALLOWED_PATHS: tuple[str, ...] = (
    "/automations/rules",
    "/calendar/appointments",
    "/calendar/slots",
    "/contacts",
    "/contacts/{id}",
    "/contacts/{id}/activities",
    "/contacts/{id}/opportunities",
    "/conversations",
    "/conversations/{id}",
    "/conversations/{id}/messages",
    "/custom-fields",
    "/email/account",
    "/health",
    "/lost-reasons",
    "/opportunities",
    "/opportunities/{id}",
    "/orgs",
    "/orgs/{id}",
    "/orgs/{id}/tenant",
    "/pipelines",
    "/pipelines/{id}",
    "/pipelines/{id}/board",
    "/pm/board",
    "/pm/tasks",
    "/pm/tasks/{id}",
    "/reports/dashboard",
    "/snapshots",
    "/staff",
    "/tags",
)


def _normalize_crm_request_path(path: str) -> str | None:
    cut = (path or "").split("?", 1)[0].split("#", 1)[0]
    if not cut.startswith("/"):
        cut = f"/{cut}"
    parts = cut.split("/")
    rest = parts[1:]
    if any((part == "" or part in {".", ".."} for part in rest)):
        return None
    return "/" + "/".join(rest)


def _crm_request_path_matches(path: str, template: str) -> bool:
    path_parts = path.split("/")
    tmpl_parts = template.split("/")
    if len(path_parts) != len(tmpl_parts):
        return False
    for live, tmpl in zip(path_parts, tmpl_parts):
        if tmpl == "{id}":
            if not live:
                return False
            continue
        if live != tmpl:
            return False
    return True


def _crm_request_path_allowed(path: str) -> bool:
    normalized = _normalize_crm_request_path(path)
    if normalized is None:
        return False
    return any(
        (_crm_request_path_matches(normalized, template) for template in _CRM_REQUEST_ALLOWED_PATHS)
    )


def _crm_request_policy(
    method: str, path: str, caller_class: str = CALLER_GENERIC
) -> dict[str, Any] | None:
    if caller_class != CALLER_GENERIC:
        return None
    normalized_method = (method or "").upper()
    slash_path = path if (path or "").startswith("/") else f"/{path or ''}"
    if normalized_method in _CRM_REQUEST_ALLOWED_METHODS and _crm_request_path_allowed(path):
        return None
    return {
        "error": "policy_refused",
        "method": normalized_method,
        "path": slash_path,
        "detail": f"crm_request refuses {normalized_method} {slash_path}",
    }


async def _request(
    method: str,
    path: str,
    *,
    org_id: str | None = None,
    params: dict | None = None,
    json_body: dict | None = None,
    write: bool = False,
    caller_class: str = CALLER_GENERIC,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    refusal = _crm_request_policy(method, path, caller_class)
    if refusal is not None:
        return refusal
    url = f"{api_base()}{path}"
    await _ensure_auth()

    async def _send() -> httpx.Response:
        headers = _headers(org_id, write=write, attach_secret=caller_class != CALLER_GENERIC)
        if extra_headers:
            headers.update(extra_headers)
        async with httpx.AsyncClient(timeout=_timeout()) as client:
            return await client.request(method, url, headers=headers, params=params, json=json_body)

    try:
        resp = await _send()
        if resp.status_code == 401 and await _refresh_access():
            resp = await _send()
    except httpx.HTTPError as exc:
        return {"error": "request_failed", "detail": str(exc), "url": url}
    if resp.status_code >= 400:
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text[:500]
        return {
            "error": "api_error",
            "status": resp.status_code,
            "detail": detail,
            "hint": "403 = the acting principal is not a member of that org (org-scoping holds). 401 = bad/expired CRM_MCP_BEARER_TOKEN."
            if resp.status_code in (401, 403)
            else None,
        }
    if resp.status_code == 204 or not resp.content:
        return {"ok": True, "status": resp.status_code}
    try:
        return resp.json()
    except Exception:
        return {"ok": True, "status": resp.status_code, "raw": resp.text[:2000]}


def _obj(res: Any) -> dict:
    if isinstance(res, dict):
        return res
    if isinstance(res, list):
        return {"items": res}
    return {"value": res}


def _decode_principal() -> dict[str, Any]:
    token = _access_token() or ""
    if not token or token.count(".") != 2:
        return {}
    try:
        payload_b64 = token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64))
        return {
            "user_id": claims.get("sub"),
            "email": claims.get("email"),
            "role": claims.get("role"),
        }
    except Exception:
        return {}


@tool
async def whoami() -> dict:
    await _ensure_auth()
    principal = _decode_principal()
    orgs = await _request("GET", "/orgs", caller_class=CALLER_NAMED)
    return {
        "principal": principal or {"note": "no readable bearer token configured"},
        "configured_org_id": default_org_id() or None,
        "actor_label": actor_label(),
        "live_sends_allowed": sends_allowed(),
        "api_base": api_base(),
        "orgs": orgs,
    }


@tool
async def list_orgs() -> dict:
    return {"orgs": await _request("GET", "/orgs", caller_class=CALLER_NAMED)}


@tool
async def search_contacts(
    query: str | None = None,
    tag: str | None = None,
    limit: int = 20,
    offset: int = 0,
    org_id: str | None = None,
) -> dict:
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if query:
        params["q"] = query
    if tag:
        params["tag"] = tag
    return await _request(
        "GET", "/contacts", org_id=org_id, params=params, caller_class=CALLER_NAMED
    )


@tool
async def get_contact(contact_id: str, org_id: str | None = None) -> dict:
    return await _request(
        "GET", f"/contacts/{contact_id}", org_id=org_id, caller_class=CALLER_NAMED
    )


@tool
async def list_pipelines(org_id: str | None = None) -> dict:
    return {
        "pipelines": await _request("GET", "/pipelines", org_id=org_id, caller_class=CALLER_NAMED)
    }


@tool
async def search_opportunities(
    pipeline_id: str | None = None,
    stage_id: str | None = None,
    contact_id: str | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
    org_id: str | None = None,
) -> dict:
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if pipeline_id:
        params["pipeline_id"] = pipeline_id
    if stage_id:
        params["stage_id"] = stage_id
    if contact_id:
        params["contact_id"] = contact_id
    if status:
        params["status"] = status
    if query:
        params["q"] = query
    res = await _request(
        "GET", "/opportunities", org_id=org_id, params=params, caller_class=CALLER_NAMED
    )
    return {"opportunities": res}


@tool
async def get_opportunity(opportunity_id: str, org_id: str | None = None) -> dict:
    res = await _request(
        "GET", f"/opportunities/{opportunity_id}", org_id=org_id, caller_class=CALLER_NAMED
    )
    return _obj(res)


@tool
async def search_activities(contact_id: str, limit: int = 50, org_id: str | None = None) -> dict:
    params = {"limit": max(1, min(limit, 200))}
    return _obj(
        await _request(
            "GET",
            f"/contacts/{contact_id}/activities",
            org_id=org_id,
            params=params,
            caller_class=CALLER_NAMED,
        )
    )


@tool
async def list_appointments(
    date_from: str | None = None, date_to: str | None = None, org_id: str | None = None
) -> dict:
    params: dict[str, Any] = {}
    if date_from:
        params["from"] = date_from
    if date_to:
        params["to"] = date_to
    return _obj(
        await _request(
            "GET",
            "/calendar/appointments",
            org_id=org_id,
            params=params or None,
            caller_class=CALLER_NAMED,
        )
    )


@tool
async def create_contact(
    first_name: str | None = None,
    last_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    company: str | None = None,
    source: str | None = None,
    tags: list[str] | None = None,
    notes: str | None = None,
    org_id: str | None = None,
) -> dict:
    body: dict[str, Any] = {
        k: v
        for k, v in {
            "first_name": first_name,
            "last_name": last_name,
            "phone": phone,
            "email": email,
            "company": company,
            "source": source or "mcp",
            "tags": tags,
            "notes": notes,
        }.items()
        if v is not None
    }
    return await _request(
        "POST", "/contacts", org_id=org_id, json_body=body, write=True, caller_class=CALLER_NAMED
    )


@tool
async def update_contact(
    contact_id: str,
    first_name: str | None = None,
    last_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    company: str | None = None,
    notes: str | None = None,
    tags: list[str] | None = None,
    org_id: str | None = None,
) -> dict:
    body: dict[str, Any] = {
        k: v
        for k, v in {
            "first_name": first_name,
            "last_name": last_name,
            "phone": phone,
            "email": email,
            "company": company,
            "notes": notes,
            "tags": tags,
        }.items()
        if v is not None
    }
    if not body:
        return {"error": "no_fields", "detail": "provide at least one field to update"}
    return await _request(
        "PATCH",
        f"/contacts/{contact_id}",
        org_id=org_id,
        json_body=body,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def add_note(contact_id: str, body: str, org_id: str | None = None) -> dict:
    if not (body or "").strip():
        return {"error": "empty_note", "detail": "note body is required"}
    return await _request(
        "POST",
        f"/contacts/{contact_id}/notes",
        org_id=org_id,
        json_body={"body": body},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def move_opportunity_stage(
    opportunity_id: str, stage_id: str, position: int | None = None, org_id: str | None = None
) -> dict:
    body: dict[str, Any] = {"stage_id": stage_id}
    if position is not None:
        body["position"] = position
    return await _request(
        "PATCH",
        f"/opportunities/{opportunity_id}",
        org_id=org_id,
        json_body=body,
        write=True,
        caller_class=CALLER_NAMED,
    )


_GATED = {
    "blocked": True,
    "attempted": False,
    "reason": "Live sends are disabled. Set CRM_MCP_ALLOW_SENDS=1 in the MCP server environment to enable. No message was sent and nothing reached telephony/Gmail.",
}


@tool
async def send_sms(contact_id: str, body: str, org_id: str | None = None) -> dict:
    if not sends_allowed():
        return {**_GATED, "tool": "send_sms", "contact_id": contact_id}
    conv = await _request(
        "POST",
        f"/contacts/{contact_id}/conversations",
        org_id=org_id,
        write=True,
        caller_class=CALLER_NAMED,
    )
    if isinstance(conv, dict) and conv.get("error"):
        return conv
    conv_id = (conv or {}).get("id") if isinstance(conv, dict) else None
    if not conv_id:
        return {
            "error": "no_conversation",
            "detail": "could not resolve a conversation",
            "raw": conv,
        }
    return await _request(
        "POST",
        f"/conversations/{conv_id}/messages",
        org_id=org_id,
        json_body={"body": body},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def send_email(
    to: str, subject: str, body: str, conversation_id: str | None = None, org_id: str | None = None
) -> dict:
    if not sends_allowed():
        return {**_GATED, "tool": "send_email", "to": to}
    payload: dict[str, Any] = {"to": to, "subject": subject, "body": body}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return await _request(
        "POST",
        "/email/send",
        org_id=org_id,
        json_body=payload,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def list_conversations(limit: int = 30, offset: int = 0, org_id: str | None = None) -> dict:
    return await _request(
        "GET",
        "/conversations",
        org_id=org_id,
        params={"limit": limit, "offset": offset},
        caller_class=CALLER_NAMED,
    )


@tool
async def get_conversation_messages(
    conversation_id: str, limit: int = 100, org_id: str | None = None
) -> dict:
    return {
        "messages": await _request(
            "GET",
            f"/conversations/{conversation_id}/messages",
            org_id=org_id,
            params={"limit": max(1, min(limit, 500))},
            caller_class=CALLER_NAMED,
        )
    }


@tool
async def send_message_in_conversation(
    conversation_id: str, body: str, org_id: str | None = None
) -> dict:
    if not sends_allowed():
        return {
            **_GATED,
            "tool": "send_message_in_conversation",
            "conversation_id": conversation_id,
        }
    return await _request(
        "POST",
        f"/conversations/{conversation_id}/messages",
        org_id=org_id,
        json_body={"body": body},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def list_contact_opportunities(contact_id: str, org_id: str | None = None) -> dict:
    return {
        "opportunities": await _request(
            "GET", f"/contacts/{contact_id}/opportunities", org_id=org_id, caller_class=CALLER_NAMED
        )
    }


@tool
async def add_tag(contact_id: str, tag: str, org_id: str | None = None) -> dict:
    return await _request(
        "POST",
        f"/contacts/{contact_id}/tags",
        org_id=org_id,
        json_body={"name": tag},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def remove_tag(contact_id: str, tag: str, org_id: str | None = None) -> dict:
    return await _request(
        "DELETE",
        f"/contacts/{contact_id}/tags/{tag}",
        org_id=org_id,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def set_custom_field(
    contact_id: str, key: str, value: Any, org_id: str | None = None
) -> dict:
    return await _request(
        "PUT",
        f"/contacts/{contact_id}/custom/{key}",
        org_id=org_id,
        json_body={"value": value},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def delete_contact(contact_id: str, org_id: str | None = None) -> dict:
    return await _request(
        "DELETE", f"/contacts/{contact_id}", org_id=org_id, write=True, caller_class=CALLER_NAMED
    )


@tool
async def list_tags(org_id: str | None = None) -> dict:
    return {"tags": await _request("GET", "/tags", org_id=org_id, caller_class=CALLER_NAMED)}


@tool
async def list_custom_fields(org_id: str | None = None) -> dict:
    return {
        "custom_fields": await _request(
            "GET", "/custom-fields", org_id=org_id, caller_class=CALLER_NAMED
        )
    }


@tool
async def get_board(pipeline_id: str, org_id: str | None = None) -> dict:
    return await _request(
        "GET", f"/pipelines/{pipeline_id}/board", org_id=org_id, caller_class=CALLER_NAMED
    )


@tool
async def create_opportunity(
    contact_id: str,
    pipeline_id: str,
    stage_id: str,
    title: str | None = None,
    value: float | None = None,
    org_id: str | None = None,
) -> dict:
    body: dict[str, Any] = {
        "contact_id": contact_id,
        "pipeline_id": pipeline_id,
        "stage_id": stage_id,
    }
    if title is not None:
        body["title"] = title
    if value is not None:
        body["value"] = value
    return await _request(
        "POST",
        "/opportunities",
        org_id=org_id,
        json_body=body,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def list_lost_reasons(org_id: str | None = None) -> dict:
    return {
        "lost_reasons": await _request(
            "GET", "/lost-reasons", org_id=org_id, caller_class=CALLER_NAMED
        )
    }




















@tool
async def list_calendar_slots(
    event_type: str = "30min",
    date_from: str | None = None,
    date_to: str | None = None,
    timezone: str = "UTC",
    org_id: str | None = None,
) -> dict:
    params: dict[str, Any] = {"event_type": event_type, "timezone": timezone}
    if date_from:
        params["from"] = date_from
    if date_to:
        params["to"] = date_to
    return _obj(
        await _request(
            "GET", "/calendar/slots", org_id=org_id, params=params, caller_class=CALLER_NAMED
        )
    )


@tool
async def book_appointment(
    contact_id: str,
    start: str,
    event_type: str = "30min",
    notes: str | None = None,
    timezone: str = "UTC",
    org_id: str | None = None,
) -> dict:
    body: dict[str, Any] = {
        "contact_id": contact_id,
        "start": start,
        "event_type": event_type,
        "timezone": timezone,
    }
    if notes:
        body["notes"] = notes
    return await _request(
        "POST",
        "/calendar/book",
        org_id=org_id,
        json_body=body,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def get_email_account(org_id: str | None = None) -> dict:
    return {
        "account": await _request("GET", "/email/account", org_id=org_id, caller_class=CALLER_NAMED)
    }


@tool
async def list_automation_rules(org_id: str | None = None) -> dict:
    return await _request("GET", "/automations/rules", org_id=org_id, caller_class=CALLER_NAMED)


@tool
async def list_staff(org_id: str | None = None) -> dict:
    return {"staff": await _request("GET", "/staff", org_id=org_id, caller_class=CALLER_NAMED)}


@tool
async def invite_staff(
    email: str,
    role: str = "member",
    phone: str | None = None,
    send_sms: bool = False,
    org_id: str | None = None,
) -> dict:
    if not sends_allowed():
        return {**_GATED, "tool": "invite_staff", "email": email}
    body: dict[str, Any] = {"email": email, "role": role, "send_sms": send_sms}
    if phone:
        body["phone"] = phone
    return await _request(
        "POST",
        "/staff/invite",
        org_id=org_id,
        json_body=body,
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def create_subaccount(name: str, org_id: str | None = None) -> dict:
    return await _request(
        "POST",
        "/orgs",
        org_id=org_id,
        json_body={"name": name},
        write=True,
        caller_class=CALLER_NAMED,
    )


@tool
async def get_org_tenant(target_org_id: str, org_id: str | None = None) -> dict:
    return await _request(
        "GET", f"/orgs/{target_org_id}/tenant", org_id=org_id, caller_class=CALLER_NAMED
    )


@tool
async def get_dashboard_report(org_id: str | None = None) -> dict:
    return await _request("GET", "/reports/dashboard", org_id=org_id, caller_class=CALLER_NAMED)


@tool
async def list_agent_runs(limit: int = 25, org_id: str | None = None) -> dict:
    return {
        "runs": await _request(
        )
    }


@tool
async def list_snapshots(org_id: str | None = None) -> dict:
    return {
        "snapshots": await _request("GET", "/snapshots", org_id=org_id, caller_class=CALLER_NAMED)
    }


@tool
async def get_health() -> dict:
    return await _request("GET", "/health", caller_class=CALLER_NAMED)


@tool
async def crm_request(
    method: str,
    path: str,
    json_body: dict | None = None,
    params: dict | None = None,
    org_id: str | None = None,
) -> dict:
    m = (method or "GET").upper()
    if m not in ("GET", "POST", "PATCH", "PUT", "DELETE"):
        return {"error": "bad_method", "detail": f"unsupported method: {method}"}
    if not path.startswith("/"):
        path = "/" + path
    return _obj(
        await _request(
            m,
            path,
            org_id=org_id,
            params=params,
            json_body=json_body,
            write=m != "GET",
            caller_class=CALLER_GENERIC,
        )
    )


def main() -> None:
    from fastmcp import FastMCP

    server = FastMCP(name=os.getenv("APP_NAME") or "CRM")
    for fn in _tools:
        server.tool(fn)
    server.run()


if __name__ == "__main__":
    main()
