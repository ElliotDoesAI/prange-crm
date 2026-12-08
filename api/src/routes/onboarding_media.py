from datetime import datetime
from typing import Any
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.creative import onboarding as onboarding_app
from src.services.creative._onboarding_media import ONBOARDING_REMINDER_KEY

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


class MediaIntakeIn(BaseModel):
    data: dict = Field(default_factory=dict)


class MediaIntakeOut(BaseModel):
    data: dict
    submitted: bool
    updated_at: datetime | None = None


class FunnelJobOut(BaseModel):
    id: str
    status: str
    demo_url: str | None = None
    funnel_url: str | None = None
    progress_step: str | None = None
    error_message: str | None = None
    updated_at: datetime | None = None


class FormDefIn(BaseModel):
    questions: list = Field(default_factory=list)


class OnboardingSettingsPatch(BaseModel):
    welcome_email: dict | None = None
    nudges: dict | None = None
    steps: dict | None = None


class BriefOut(BaseModel):
    has_intake: bool
    business_name: str | None = None
    summary: str | None = None
    raw: str | None = None


@router.get("/media", response_model=MediaIntakeOut)
async def get_media_onboarding(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> MediaIntakeOut:
    with http_errors():
        return MediaIntakeOut(**await onboarding_app(bind_scope(db, ctx)).get_media())


@router.put("/media", response_model=MediaIntakeOut)
async def put_media_onboarding(
    payload: MediaIntakeIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> MediaIntakeOut:
    with http_errors():
        return MediaIntakeOut(
            **await onboarding_app(bind_scope(db, ctx)).put_media(
                payload.data, is_client=bool(getattr(ctx.member, "is_client", False))
            )
        )


@router.post("/media/submit", response_model=MediaIntakeOut)
async def submit_media_onboarding(
    payload: MediaIntakeIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> MediaIntakeOut:
    with http_errors():
        return MediaIntakeOut(
            **await onboarding_app(bind_scope(db, ctx)).submit_media(
                payload.data, is_client=bool(getattr(ctx.member, "is_client", False))
            )
        )


@router.get("/media/job", response_model=FunnelJobOut | None)
async def get_media_funnel_job(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> FunnelJobOut | None:
    with http_errors():
        row = await onboarding_app(bind_scope(db, ctx)).latest_job()
    return FunnelJobOut(**row) if row else None


@router.get("/form")
async def get_active_form(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await onboarding_app(bind_scope(db, ctx)).active_form()


@router.get("/form-def")
async def get_form_def(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await onboarding_app(bind_scope(db, ctx)).get_form_def()


@router.put("/form-def")
async def put_form_def(
    payload: FormDefIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await onboarding_app(bind_scope(db, ctx)).put_form_def(payload.questions)


@router.get("/settings")
async def get_onboarding_settings(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    with http_errors():
        return onboarding_app(bind_scope(db, ctx)).settings()


@router.patch("/settings")
async def patch_onboarding_settings(
    payload: OnboardingSettingsPatch,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    with http_errors():
        return await onboarding_app(bind_scope(db, ctx)).patch_settings(
            payload.model_dump(exclude_unset=True)
        )


@router.get("/brief", response_model=BriefOut)
async def get_onboarding_brief(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> BriefOut:
    with http_errors():
        return BriefOut(**await onboarding_app(bind_scope(db, ctx)).brief())


enforce_module(
    router,
    "settings",
    overrides={
        "/onboarding/media": "contacts",
        "/onboarding/media/submit": "contacts",
        "/onboarding/media/job": "contacts",
        "/onboarding/form": "contacts",
    },
)
__all__ = ("ONBOARDING_REMINDER_KEY", "router")
