from __future__ import annotations
from typing import Any
from fastapi import Depends, HTTPException, Request, status
from fastapi.routing import APIRoute
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import _dependant_resolves, route_is_org_scoped

WINDOW_GATE_MARKER = "client_window"
WINDOW_DETAIL = "outside client window"
ALWAYS_ALLOWED_PREFIXES: tuple[str, ...] = (
    "/dashboard/settings",
    "/dashboard/get-started",
    "/dashboard/launchpad",
)
CLIENT_PRESET_NAV: tuple[str, ...] = (
    "/dashboard/get-started",
    "/dashboard/inbox",
    "/dashboard/contacts",
    "/dashboard/calendars",
    "/dashboard/reports",
)
NAV_HREF_ALIASES: dict[str, str] = {
    "/dashboard/launchpad": "/dashboard/get-started",
    "/dashboard/tasks": "/dashboard/inbox",
}
_UNPREFIXED_TO_DASHBOARD: dict[str, str] = {
    href[len("/dashboard") :]: href
    for href in (*CLIENT_PRESET_NAV, *ALWAYS_ALLOWED_PREFIXES, "/dashboard/pipeline")
}
WINDOW_PATH_TABLE: tuple[tuple[str, str], ...] = (
    ("/api/v1/contacts", "/dashboard/contacts"),
    ("/api/v1/conversations", "/dashboard/inbox"),
    ("/api/v1/pipelines", "/dashboard/pipeline"),
    ("/api/v1/opportunities", "/dashboard/pipeline"),
    ("/api/v1/lost-reasons", "/dashboard/pipeline"),
    ("/api/v1/calendar", "/dashboard/calendars"),
    ("/api/v1/scheduling", "/dashboard/calendars"),
    ("/api/v1/calendar-connect", "/dashboard/settings"),
    ("/api/v1/reports", "/dashboard/reports"),
    ("/api/v1/snapshots", "/dashboard/reports"),
    ("/api/v1/geo", "/dashboard/reports"),
    ("/api/v1/reputation", "/dashboard/reports"),
    ("/api/v1/ads", "/dashboard/marketing"),
    ("/api/v1/social", "/dashboard/marketing"),
    ("/api/v1/funnels", "/dashboard/marketing"),
    ("/api/v1/forms", "/dashboard/marketing"),
    ("/api/v1/trigger-links", "/dashboard/marketing"),
    ("/api/v1/automation", "/dashboard/automation"),
    ("/api/v1/automations", "/dashboard/automation"),
    ("/api/v1/agents", "/dashboard/ai"),
    ("/api/v1/agent", "/dashboard/ai"),
    ("/api/v1/checkout", "/dashboard/offers"),
    ("/api/v1/connect", "/dashboard/sales"),
    ("/api/v1/calls", "/dashboard/inbox"),
    ("/api/v1/quotes", "/dashboard/sales"),
    ("/api/v1/jobs", "/dashboard/sales"),
    ("/api/v1/price-book", "/dashboard/sales"),
    ("/api/v1/client-invoices", "/dashboard/sales"),
    ("/api/v1/properties", "/dashboard/sales"),
    ("/api/v1/proposals", "/dashboard/sales"),
    ("/api/v1/onboarding", "/dashboard/get-started"),
    ("/api/v1/connectors", "/dashboard/settings"),
    ("/api/v1/custom-objects", "/dashboard/settings"),
    ("/api/v1/orgs", "/dashboard/settings"),
    ("/api/v1/email", "/dashboard/settings"),
    ("/api/v1/kb", "/dashboard/settings"),
    ("/api/v1/provisioning", "/dashboard/settings"),
    ("/api/v1/tags", "/dashboard/contacts"),
    ("/api/v1/custom-field-folders", "/dashboard/contacts"),
    ("/api/v1/custom-fields", "/dashboard/contacts"),
    ("/api/v1/custom-values", "/dashboard/contacts"),
    ("/api/v1/associations", "/dashboard/contacts"),
    ("/api/v1/suppression", "/dashboard/inbox"),
    ("/api/v1/permission-sets", "/dashboard/settings"),
    ("/api/v1/members", "/dashboard/settings"),
    ("/api/v1/impersonate", "/dashboard/settings"),
    ("/api/v1/impersonatable-users", "/dashboard/settings"),
    ("/api/v1/audit-log", "/dashboard/settings"),
)
WINDOW_UNGATED: dict[str, str] = {
    "/api/v1/me": "identity bootstrap; /me returns raw client_window and is not the lockstep channel",
    "/api/v1/me/prefs": "per-user UI prefs blob, not a curated nav surface",
    "/api/v1/device-tokens": "mobile push device binding, not a curated nav surface",
    "/api/v1/notifications": "operator bell, not a curated nav surface",
    "/api/v1/feature-flags": "flag map required to render any in-window surface",
    "/api/v1/push": "push transport supporting the signed-in device, not a nav surface",
    "/api/v1/team": "team chat already refuses clients at the handler; not client-grantable",
    "/api/v1/staff": "Staff directory for the managing workspace",
    "/api/v1/pm": "platform work board, not a client nav surface",
    "/api/v1/action-grants": "org/platform-admin authority surface; not a client nav surface",
}
_DEP_CACHE: dict[object, Any] = {}


def canonicalize_href(href: str) -> str:
    if not isinstance(href, str):
        return ""
    current = href.strip()
    if not current:
        return ""
    current = _UNPREFIXED_TO_DASHBOARD.get(current, current)
    for _ in range(8):
        nxt = NAV_HREF_ALIASES.get(current)
        if not nxt or nxt == current:
            break
        current = nxt
    return current


def _stored_nav(cw: Any) -> list[str] | None:
    if not isinstance(cw, dict):
        return None
    enabled = cw.get("enabled")
    nav = cw.get("nav")
    if enabled is True and isinstance(nav, list) and (len(nav) > 0):
        cleaned = [item.strip() for item in nav if isinstance(item, str) and item.strip()]
        if cleaned:
            return cleaned
    return None


def resolve_client_window(org: Any) -> frozenset[str]:
    nav: list[str] | None = None
    try:
        organization = getattr(org, "org", None)
        settings = getattr(organization, "settings", None) if organization is not None else None
        cw = settings.get("client_window") if isinstance(settings, dict) else None
        nav = _stored_nav(cw)
    except Exception:
        nav = None
    if nav is None:
        nav = list(CLIENT_PRESET_NAV)
    allowed = {canonicalize_href(href) for href in (*nav, *ALWAYS_ALLOWED_PREFIXES)}
    allowed.discard("")
    allowed.discard("/dashboard")
    return frozenset(allowed)


def _path_matches(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def href_for_request_path(path: str) -> str | None:
    if not isinstance(path, str) or not path:
        return None
    for prefix in WINDOW_UNGATED:
        if _path_matches(path, prefix):
            return None
    best: str | None = None
    best_len = -1
    for prefix, href in WINDOW_PATH_TABLE:
        if _path_matches(path, prefix) and len(prefix) > best_len:
            best = href
            best_len = len(prefix)
    return best


def href_allowed(href: str, allowed: frozenset[str]) -> bool:
    canon = canonicalize_href(href) or href
    return any((canon == item or canon.startswith(item + "/") for item in allowed))


def _window_dependency(org_dependency: Any):
    cached = _DEP_CACHE.get(org_dependency)
    if cached is not None:
        return cached

    async def require_client_window(
        request: Request, org: OrgContext = Depends(org_dependency)
    ) -> OrgContext:
        member = getattr(org, "member", None)
        if member is None or not bool(getattr(member, "is_client", False)):
            return org
        href = href_for_request_path(request.url.path)
        if href is None:
            return org
        allowed = resolve_client_window(org)
        if href_allowed(href, allowed):
            return org
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=WINDOW_DETAIL)

    require_client_window.gate_marker = WINDOW_GATE_MARKER
    require_client_window.gate_wall = "client_window"
    _DEP_CACHE[org_dependency] = require_client_window
    return require_client_window


def _already_marked(route: APIRoute) -> bool:
    for dep in route.dependencies:
        fn = getattr(dep, "dependency", None)
        if getattr(fn, "gate_marker", None) == WINDOW_GATE_MARKER:
            return True
    return False


def enforce_client_window(router) -> None:
    for route in router.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route_is_org_scoped(route):
            continue
        if _already_marked(route):
            continue
        org_dependency = get_current_org
        route.dependencies.append(Depends(_window_dependency(org_dependency)))
