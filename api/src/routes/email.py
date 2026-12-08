from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.customer_engagement import EmailOAuth, email_oauth
from src.services.customer_engagement import email as email_app

router = APIRouter(prefix="/email", tags=["email"])


def _redirect_uri() -> str:
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/api/v1/email/oauth/callback"


class ConnectUrlOut(BaseModel):
    url: str


class EmailAccountOut(BaseModel):
    id: str
    email: str
    status: str
    connected_at: datetime | None = None
    from_name: str | None = None


class SendEmailBody(BaseModel):
    to: EmailStr
    subject: str
    body: str
    conversation_id: str | None = None


class SendEmailOut(BaseModel):
    status: str
    message_id: str | None = None


class FromNameBody(BaseModel):
    from_name: str | None = None


class FromNameOut(BaseModel):
    from_name: str | None = None


@router.get("/connect-url", response_model=ConnectUrlOut)
async def connect_url(org: OrgContext = Depends(get_current_org)) -> ConnectUrlOut:
    if not settings.google_oauth_client_id:
        raise HTTPException(status_code=503, detail="Google OAuth is not configured")
    url = EmailOAuth.connect_url(
        org_id=org.org.id, member_user_id=org.user.user_id, redirect_uri=_redirect_uri()
    )
    return ConnectUrlOut(url=url)


@router.get("/oauth/callback")
async def oauth_callback(
    code: str = Query(...), state: str = Query(...), db: AsyncSession = Depends(get_db)
) -> RedirectResponse:
    settings_url = f"{(settings.app_base_url or '').rstrip('/')}/dashboard/settings"
    status = await email_oauth(db).complete(code=code, state=state, redirect_uri=_redirect_uri())
    return RedirectResponse(url=f"{settings_url}?email={status}")


@router.get("/account", response_model=EmailAccountOut | None)
async def get_account(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> EmailAccountOut | None:
    """Return the org's connected mailbox, or null if none is connected."""
    with http_errors():
        acct = await email_app(bind_scope(db, org)).get_account()
    if not acct:
        return None
    return EmailAccountOut(
        id=acct.id,
        email=acct.email,
        status=acct.status,
        connected_at=acct.connected_at,
        from_name=acct.from_name,
    )


@router.get("/accounts", response_model=list[EmailAccountOut])
async def list_accounts(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[EmailAccountOut]:
    with http_errors():
        rows = await email_app(bind_scope(db, org)).list_accounts()
    return [
        EmailAccountOut(
            id=row.id,
            email=row.email,
            status=row.status,
            connected_at=row.connected_at,
            from_name=row.from_name,
        )
        for row in rows
    ]


@router.delete("/account")
async def disconnect_account(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        deleted = await email_app(bind_scope(db, org)).disconnect_account()
    return {"ok": True, "deleted": deleted}


@router.put("/from-name", response_model=FromNameOut)
async def set_from_name(
    payload: FromNameBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> FromNameOut:
    with http_errors():
        name = await email_app(bind_scope(db, org)).set_from_name(payload.from_name)
    return FromNameOut(from_name=name)


@router.post("/send", response_model=SendEmailOut)
async def send_email(
    payload: SendEmailBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> SendEmailOut:
    with http_errors():
        result = await email_app(bind_scope(db, org)).send(
            to=str(payload.to),
            subject=payload.subject,
            body=payload.body,
            conversation_id=payload.conversation_id,
        )
    return SendEmailOut(status=result.status, message_id=result.message_id)


enforce_module(router, "conversations")
