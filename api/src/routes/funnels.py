from __future__ import annotations
import json
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db, get_db_public
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.creative import funnel_public as funnel_public_app
from src.services.creative import funnels as funnels_app

NotClient = Depends(require_not_client)
router = APIRouter(prefix="/funnels", tags=["funnels"])
public_router = APIRouter(prefix="/public/funnels", tags=["funnels-public"])


class FunnelIn(BaseModel):
    slug: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=255)
    template_kind: str | None = Field(default=None, max_length=40)
    theme: dict | None = None
    score_threshold: int | None = None


class FunnelUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=1, max_length=128)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    status: str | None = None
    theme: dict | None = None
    meta: dict | None = None
    score_threshold: int | None = None


class StepIn(BaseModel):
    kind: str = Field(description="question | content | capture | booking | payment | result")
    config: dict = Field(default_factory=dict)
    score_weights: dict | None = None
    order_index: int | None = None


class StepUpdate(BaseModel):
    kind: str | None = None
    config: dict | None = None
    score_weights: dict | None = None
    order_index: int | None = None


class ReorderIn(BaseModel):
    ordered_ids: list[uuid.UUID] = Field(min_length=1)


class RuleIn(BaseModel):
    from_step_id: uuid.UUID | None = None
    condition: dict = Field(default_factory=dict)
    action: str = Field(description="goto_step | set_score | disqualify | tag")
    target_step_id: uuid.UUID | None = None
    score_delta: int = 0
    meta: dict | None = None


class RuleUpdate(BaseModel):
    from_step_id: uuid.UUID | None = None
    condition: dict | None = None
    action: str | None = None
    target_step_id: uuid.UUID | None = None
    score_delta: int | None = None
    meta: dict | None = None


class FromTemplateIn(BaseModel):
    template_key: str
    name: str | None = Field(default=None, max_length=255)
    slug: str | None = Field(default=None, max_length=128)


class HostSlugIn(BaseModel):
    slug: str = Field(min_length=1, max_length=63)


class StartIn(BaseModel):
    visitor_id: str | None = Field(default=None, max_length=128)
    utm: dict | None = None
    device: str | None = Field(default=None, max_length=16)
    referrer: str | None = Field(default=None, max_length=1024)
    params: dict | None = None


_ANSWER_VALUE_MAX = 2000
_ANSWER_LIST_MAX = 50


class AnswerIn(BaseModel):
    step_id: uuid.UUID
    value: str | list[str] = ""

    @field_validator("value")
    @classmethod
    def _cap_value(cls, v: str | list[str]) -> str | list[str]:
        if isinstance(v, str):
            if len(v) > _ANSWER_VALUE_MAX:
                raise ValueError(f"value exceeds {_ANSWER_VALUE_MAX} chars")
        elif isinstance(v, list):
            if len(v) > _ANSWER_LIST_MAX:
                raise ValueError(f"too many values (max {_ANSWER_LIST_MAX})")
            for el in v:
                if isinstance(el, str) and len(el) > _ANSWER_VALUE_MAX:
                    raise ValueError(f"value element exceeds {_ANSWER_VALUE_MAX} chars")
        return v


class CaptureIn(BaseModel):
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=20)
    company: str | None = Field(default=None, max_length=255)
    test: bool = False


class CompleteIn(BaseModel):
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=20)
    company: str | None = Field(default=None, max_length=255)
    utm: dict | None = None
    test: bool = False


@router.get("")
async def list_funnels(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).list()


@router.post("", status_code=201, dependencies=[NotClient])
async def create_funnel(
    body: FunnelIn, ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).create(
            slug=body.slug,
            name=body.name,
            template_kind=body.template_kind,
            theme=body.theme,
            score_threshold=body.score_threshold,
        )


@router.get("/templates")
async def list_templates_route(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).templates()


@router.post("/from-template", status_code=201, dependencies=[NotClient])
async def create_from_template(
    body: FromTemplateIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).create_from_template(
            template_key=body.template_key, name=body.name, slug=body.slug
        )


@router.get("/metrics/summary")
async def metrics_summary_route(
    days: int = Query(default=30, ge=1, le=365),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).metrics_summary(days=days)


@router.get("/host-slug")
async def get_host_slug_route(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).get_host_slug()


@router.put("/host-slug", dependencies=[NotClient])
async def put_host_slug_route(
    body: HostSlugIn, ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).set_host_slug(body.slug)


@router.get("/{funnel_id}")
async def get_funnel(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).get(funnel_id)


@router.patch("/{funnel_id}", dependencies=[NotClient])
async def update_funnel(
    funnel_id: uuid.UUID,
    body: FunnelUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).update(
            funnel_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/{funnel_id}", dependencies=[NotClient])
async def delete_funnel(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).delete(funnel_id)


@router.post("/{funnel_id}/duplicate", status_code=201, dependencies=[NotClient])
async def duplicate_funnel(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).duplicate(funnel_id)


@router.post("/{funnel_id}/steps", status_code=201, dependencies=[NotClient])
async def create_step(
    funnel_id: uuid.UUID,
    body: StepIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).create_step(funnel_id, body.model_dump())


@router.post("/{funnel_id}/steps/reorder", dependencies=[NotClient])
async def reorder_steps(
    funnel_id: uuid.UUID,
    body: ReorderIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).reorder_steps(funnel_id, body.ordered_ids)


@router.patch("/{funnel_id}/steps/{step_id}", dependencies=[NotClient])
async def update_step(
    funnel_id: uuid.UUID,
    step_id: uuid.UUID,
    body: StepUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).update_step(
            funnel_id, step_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/{funnel_id}/steps/{step_id}", dependencies=[NotClient])
async def delete_step(
    funnel_id: uuid.UUID,
    step_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).delete_step(funnel_id, step_id)


@router.post("/{funnel_id}/rules", status_code=201, dependencies=[NotClient])
async def create_rule(
    funnel_id: uuid.UUID,
    body: RuleIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).create_rule(funnel_id, body.model_dump())


@router.patch("/{funnel_id}/rules/{rule_id}", dependencies=[NotClient])
async def update_rule(
    funnel_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: RuleUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).update_rule(
            funnel_id, rule_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/{funnel_id}/rules/{rule_id}", dependencies=[NotClient])
async def delete_rule(
    funnel_id: uuid.UUID,
    rule_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).delete_rule(funnel_id, rule_id)


@router.get("/{funnel_id}/sessions")
async def list_sessions(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).list_sessions(funnel_id)


@router.get("/{funnel_id}/leads")
async def list_leads(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).list_leads(funnel_id)


@router.get("/{funnel_id}/metrics")
async def funnel_metrics_route(
    funnel_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=365),
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).metrics(funnel_id, days=days)


@router.post("/seed-demo", status_code=201, dependencies=[NotClient])
async def seed_demo_funnel(
    ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).seed_demo()


@public_router.get("/resolve")
async def public_resolve(
    host: str = Query(...), slug: str = Query(...), db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await funnel_public_app(db).resolve(host, slug)


@router.post("/{funnel_id}/preview-token")
async def mint_preview_token(
    funnel_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await funnels_app(bind_scope(db, ctx)).mint_preview_token(
            funnel_id, user_id=ctx.user.user_id
        )


@public_router.get("/{funnel_id}")
async def public_get_funnel(
    funnel_id: uuid.UUID,
    response: Response,
    preview_token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db_public),
) -> dict:
    with http_errors():
        payload, is_preview = await funnel_public_app(db).get(
            funnel_id, preview_token=preview_token
        )
    if is_preview:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return payload


@public_router.post("/{funnel_id}/sessions", status_code=201)
async def public_start_session(
    funnel_id: uuid.UUID,
    body: StartIn,
    preview_token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db_public),
) -> dict:
    with http_errors():
        return await funnel_public_app(db).start(
            funnel_id,
            preview_token=preview_token,
            visitor_id=body.visitor_id,
            utm=body.utm,
            device=body.device,
            referrer=body.referrer,
            params=body.params,
        )


@public_router.post("/sessions/{session_id}/answer")
async def public_answer(
    session_id: uuid.UUID, body: AnswerIn, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await funnel_public_app(db).answer(
            session_id, step_id=body.step_id, value=body.value
        )


@public_router.post("/sessions/{session_id}/capture")
async def public_capture(
    session_id: uuid.UUID, body: CaptureIn, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await funnel_public_app(db).capture(
            session_id,
            first_name=body.first_name,
            last_name=body.last_name,
            email=body.email,
            phone=body.phone,
            company=body.company,
            test=body.test,
        )


@public_router.post("/sessions/{session_id}/complete")
async def public_complete(
    session_id: uuid.UUID, body: CompleteIn, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await funnel_public_app(db).complete(
            session_id,
            first_name=body.first_name,
            last_name=body.last_name,
            email=body.email,
            phone=body.phone,
            company=body.company,
            utm=body.utm,
            test=body.test,
        )


@public_router.post("/sessions/{session_id}/events", status_code=204)
async def public_events(
    session_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db_public)
) -> Response:
    raw = await request.body()
    try:
        payload = json.loads(raw or b"{}")
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="invalid JSON body")
    events = payload.get("events") if isinstance(payload, dict) else None
    with http_errors():
        await funnel_public_app(db).record_events(session_id, events)
    return Response(status_code=204)


enforce_module(router, "ads_media")
