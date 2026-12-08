from src.core.config import settings as product_settings
import logging
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.permissions import enforce_module
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.integrations import google_mail, supabase_admin
from src.integrations.telephony import send_sms
from src.routes._http import bind_scope, http_errors
from src.services.administration import staff as staff_app
from src.services.administration._staff import tenant_sms_sender
from src.services.email_accounts import fresh_access_token

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/staff", tags=["staff"])
MUTATING_ROLES = {"owner", "admin"}
VALID_ROLES = {"owner", "admin", "member"}


class StaffMember(BaseModel):
    user_id: uuid.UUID
    email: str | None
    role: str
    created_at: str | None


class InviteRequest(BaseModel):
    email: EmailStr | None = None
    role: str = Field(default="member")
    phone: str | None = None
    is_client: bool = False

    @model_validator(mode="after")
    def _require_email_or_phone(self) -> "InviteRequest":
        if not self.email and (not self.phone):
            raise ValueError("Provide an email, a phone, or both.")
        return self


class RoleUpdateRequest(BaseModel):
    role: str


def _require_mutating_role(org: OrgContext) -> None:
    if org.member.role not in MUTATING_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only owners and admins can manage staff."
        )


def _validate_role(role: str) -> None:
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid role '{role}'. Must be one of: {sorted(VALID_ROLES)}.",
        )


async def _deliver_invite(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    org_name: str,
    email: str | None,
    link: str,
    phone: str | None,
    kind: str = "invite",
) -> dict:
    delivered = {"email": False, "sms": False}
    notes: list[str] = []
    if kind == "login":
        message = (
            f"You've been invited to {org_name} on {product_settings.app_name}. Sign in: {link}"
        )
    else:
        message = f"You've been invited to {org_name} on {product_settings.app_name}. Click to set your password and sign in: {link}"
    want_sms = bool(phone)
    if want_sms:
        sender = await tenant_sms_sender(db, org_id)
        if sender is not None:
            sms_from, location_id = sender
            result = await send_sms(
                db=db, location_id=location_id, to=phone, body=message, from_number=sms_from
            )
            delivered["sms"] = result.get("status") == "sent"
            if not delivered["sms"]:
                notes.append(f"sms_{result.get('status', 'failed')}")
        else:
            notes.append("sms_unavailable_no_tenant")
    elif email:
        from src.core.tenancy import AGENCY_ORG_ID
        from src.services.email_accounts import canonical_org_account

        acct = await canonical_org_account(db, org_id, require_scope="gmail.send")
        via_platform = False
        if acct is None and org_id != AGENCY_ORG_ID:
            acct = await canonical_org_account(db, AGENCY_ORG_ID, require_scope="gmail.send")
            via_platform = acct is not None
        if acct is not None:
            try:
                access_token = await fresh_access_token(db, acct)
                result = await google_mail.send_email(
                    from_email=acct.email,
                    access_token=access_token,
                    to=email,
                    subject=f"You're invited to {org_name} on {product_settings.app_name}",
                    body_text=message,
                    from_name=org_name or f"{product_settings.app_name}",
                )
                delivered["email"] = result.get("status") == "sent"
                if delivered["email"] and via_platform:
                    notes.append("sent_via_platform_mailbox")
                if not delivered["email"]:
                    notes.append("email_send_failed")
            except Exception as exc:
                logger.warning("staff.invite.email_error %s", type(exc).__name__)
                notes.append("email_send_failed")
        else:
            notes.append("email_unavailable")
    else:
        notes.append("no_recipient")
    channels = [c for c, ok in delivered.items() if ok]
    return {**delivered, "channels": channels, "notes": notes}


@router.get("", response_model=list[StaffMember])
async def list_staff(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[StaffMember]:
    with http_errors():
        rows = await staff_app(bind_scope(db, org)).list()
    return [StaffMember.model_validate(row) for row in rows]


@router.post("/invite")
async def invite_staff(
    body: InviteRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_mutating_role(org)
    _validate_role(body.role)
    if not body.email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="An email is required to create a teammate account. Add an email (a phone alone can't create or link a login yet).",
        )
    email = str(body.email)
    base = (settings.app_base_url or "").rstrip("/")
    redirect_to = f"{base}/dashboard"
    login_url = f"{base}/login?org={org.org.id}"
    with http_errors():
        return await staff_app(bind_scope(db, org)).invite(
            email=email,
            role=body.role,
            is_client=body.is_client,
            configured=supabase_admin.is_configured(),
            create_user=supabase_admin.create_user,
            mint_link=lambda invited_email, dest: supabase_admin.invite_link(
                invited_email, redirect_to=dest
            ),
            deliver=_deliver_invite,
            phone=body.phone,
            org_name=org.org.name,
            redirect_to=redirect_to,
            login_url=login_url,
        )


@router.patch("/{user_id}")
async def update_staff_role(
    user_id: uuid.UUID,
    body: RoleUpdateRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_mutating_role(org)
    with http_errors():
        return await staff_app(bind_scope(db, org)).update_role(user_id, body.role)


@router.delete("/{user_id}")
async def remove_staff(
    user_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_mutating_role(org)
    with http_errors():
        return await staff_app(bind_scope(db, org)).remove(user_id)


enforce_module(router, "settings")
