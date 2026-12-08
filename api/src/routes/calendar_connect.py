from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.routes._http import bind_scope, http_errors
from src.services.scheduling import complete_oauth
from src.services.scheduling import connect as connect_app

router = APIRouter(prefix="/calendar-connect", tags=["calendar-connect"])
callback_router = APIRouter(prefix="/calendar-connect", tags=["calendar-connect"])


class ConnectUrlOut(BaseModel):
    url: str


class CalendarOption(BaseModel):
    id: str
    summary: str
    primary: bool = False
    writable: bool = False


class StatusOut(BaseModel):
    connected: bool
    email: str | None = None
    status: str | None = None
    needs_reconnect: bool = False
    freebusy_scope_granted: bool = False
    connected_at: datetime | None = None
    conflict_calendar_ids: list[str] | None = None
    write_calendar_id: str | None = None
    calendars: list[CalendarOption] = []
    oauth_configured: bool = True
    sync_warnings: dict = Field(default_factory=dict)


class ConfigIn(BaseModel):
    conflict_calendar_ids: list[str] | None = None
    write_calendar_id: str | None = None


def _status_out(result) -> StatusOut:
    return StatusOut(
        connected=result.connected,
        email=result.email,
        status=result.status,
        needs_reconnect=result.needs_reconnect,
        freebusy_scope_granted=result.freebusy_scope_granted,
        connected_at=result.connected_at,
        conflict_calendar_ids=result.conflict_calendar_ids,
        write_calendar_id=result.write_calendar_id,
        calendars=[
            CalendarOption(
                id=item.id, summary=item.summary, primary=item.primary, writable=item.writable
            )
            for item in result.calendars
        ],
        oauth_configured=result.oauth_configured,
        sync_warnings=dict(getattr(result, "sync_warnings", None) or {}),
    )


@router.get("/status", response_model=StatusOut)
async def get_status(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> StatusOut:
    with http_errors():
        return _status_out(await connect_app(bind_scope(db, org)).status())


@router.get("/url", response_model=ConnectUrlOut)
async def connect_url(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> ConnectUrlOut:
    with http_errors():
        return ConnectUrlOut(url=connect_app(bind_scope(db, org)).authorize_url())


@callback_router.get("/callback")
async def oauth_callback(
    code: str = Query(...), state: str = Query(...), db: AsyncSession = Depends(get_db)
) -> RedirectResponse:
    url = await complete_oauth(db, code=code, state=state)
    return RedirectResponse(url=url)


@router.put("/config", response_model=StatusOut)
async def save_config(
    body: ConfigIn, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> StatusOut:
    with http_errors():
        return _status_out(
            await connect_app(bind_scope(db, org)).save_config(
                conflict_calendar_ids=body.conflict_calendar_ids,
                write_calendar_id=body.write_calendar_id,
            )
        )


@router.delete("")
async def disconnect(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await connect_app(bind_scope(db, org)).disconnect()


from src.core.permissions import enforce_module

enforce_module(router, "calendar")
