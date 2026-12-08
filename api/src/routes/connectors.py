from __future__ import annotations
import logging
from datetime import date, datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.connectors.replay import connector_replay
from src.core.config import settings
from src.core.database import get_db, get_db_context
from src.core.dependencies import OrgContext, get_current_org
from src.core.oauth_state import verify_connector
from src.routes._http import bind_scope, http_errors
from src.services._errors import InvalidInput
from src.services.acquisition import connector_hooks as connector_hooks_app
from src.services.acquisition import connector_oauth as connector_oauth_app
from src.services.acquisition import connectors as connectors_app

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/connectors", tags=["connectors"])
webhooks_bridge_router = APIRouter(prefix="/connectors", tags=["connectors"])


class ConnectorOut(BaseModel):
    provider: str
    connected: bool
    external_account_id: str | None = None
    account_name: str | None = None
    scopes: str | None = None
    last_sync_at: str | None = None
    status: str | None = None
    last_error: str | None = None


class AuthorizeOut(BaseModel):
    authorize_url: str


class SyncOut(BaseModel):
    ok: bool
    result: dict


class ReplayIn(BaseModel):
    event_id: UUID | None = None
    force: bool = False
    since: datetime | None = None
    until: datetime | None = None
    statuses: list[str] | None = None
    limit: int | None = None


class ReplaySkip(BaseModel):
    id: str
    reason: str


class ReplayOut(BaseModel):
    ok: bool
    claimed: int
    applied: int
    skipped: list[ReplaySkip]


class DisconnectOut(BaseModel):
    ok: bool
    provider: str
    outcome: str


class VisitOut(BaseModel):
    id: str | None = None
    title: str | None = None
    start: str | None = None
    end: str | None = None
    all_day: bool = False
    status: str | None = None
    client_name: str | None = None


def _callback_url(request: Request, provider: str) -> str:
    base = (settings.public_base_url or str(request.base_url)).rstrip("/")
    return f"{base}/api/v1/connectors/{provider}/callback"


@router.get("", response_model=list[ConnectorOut])
async def list_connectors(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[ConnectorOut]:
    with http_errors():
        rows = await connectors_app(bind_scope(db, org)).list()
    return [ConnectorOut(**row) for row in rows]


@router.get("/{provider}/authorize", response_model=AuthorizeOut)
async def authorize(
    provider: str,
    request: Request,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> AuthorizeOut:
    with http_errors():
        url = connectors_app(bind_scope(db, org)).authorize_url(
            provider, redirect_uri=_callback_url(request, provider)
        )
    return AuthorizeOut(authorize_url=url)


@router.get("/{provider}/callback")
async def callback(
    provider: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    realm_id: str | None = Query(default=None, alias="realmId"),
) -> RedirectResponse:
    _base = (settings.app_base_url or settings.public_base_url or "").rstrip("/")
    settings_url = f"{_base}/dashboard/settings"
    if error:
        logger.warning("connectors.%s.callback_error: %s", provider, error)
        return RedirectResponse(
            url=f"{settings_url}?connector={provider}&error={error}",
            status_code=status.HTTP_302_FOUND,
        )
    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="missing code or state")
    org_id = verify_connector(state, provider)
    if org_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid state")
    with http_errors():
        ok = await connector_oauth_app(db).exchange_for_org(
            provider,
            org_id=org_id,
            code=code,
            redirect_uri=_callback_url(request, provider),
            realm_id=realm_id,
        )
    if not ok:
        return RedirectResponse(
            url=f"{settings_url}?connector={provider}&error=exchange_failed",
            status_code=status.HTTP_302_FOUND,
        )
    return RedirectResponse(
        url=f"{settings_url}?connector={provider}&connected=1", status_code=status.HTTP_302_FOUND
    )


@router.post("/{provider}/sync", response_model=SyncOut)
async def sync(
    provider: str, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> SyncOut:
    with http_errors():
        result = await connectors_app(bind_scope(db, org)).sync(provider)
    return SyncOut(**result)


@router.post("/{provider}/replay", response_model=ReplayOut)
async def replay(
    provider: str,
    body: ReplayIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ReplayOut:
    with http_errors():
        svc = connector_replay(bind_scope(db, org))
        if body.event_id is not None:
            result = await svc.replay_event(provider, body.event_id, force=body.force)
        elif body.since is not None and body.until is not None:
            result = await svc.replay_range(
                provider,
                since=body.since,
                until=body.until,
                statuses=body.statuses,
                limit=body.limit,
                force=body.force,
            )
        else:
            raise InvalidInput("replay requires event_id or since+until")
    return ReplayOut(**result)


@router.delete("/{provider}", response_model=DisconnectOut)
async def disconnect(
    provider: str, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> DisconnectOut:
    with http_errors():
        result = await connectors_app(bind_scope(db, org)).disconnect(provider)
    return DisconnectOut(**result)


@router.get("/jobber/visits", response_model=list[VisitOut])
async def jobber_visits(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[VisitOut]:
    with http_errors():
        rows = await connectors_app(bind_scope(db, org)).jobber_visits(start=start, end=end)
    return [VisitOut(**row) for row in rows]


@webhooks_bridge_router.post("/jobber/webhook")
async def jobber_webhook(
    request: Request, x_jobber_hmac_sha256: str | None = Header(default=None)
) -> dict:
    raw = await request.body()
    async with get_db_context(system="connectors") as db:
        with http_errors():
            return await connector_hooks_app(db).jobber_webhook(raw, x_jobber_hmac_sha256)


from src.core.permissions import enforce_client_wall, enforce_module

enforce_module(router, "settings")
enforce_client_wall(router)
