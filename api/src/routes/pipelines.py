import uuid
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.crm import Contact, LostReason, Opportunity, Pipeline
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.customer_relationships import pipelines as pipeline_app
from src.services.forecast import effective_probability, weighted_value

router = APIRouter()


class StageOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    position: int
    win_probability: int | None = None


class PipelineOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    is_default: bool
    position: int = 0
    created_at: object
    stages: list[StageOut] = []


class PipelineCreate(BaseModel):
    name: str
    is_default: bool = False
    stages: list[str] | None = None


class PipelineReorder(BaseModel):
    pipeline_ids: list[uuid.UUID]


class StageInput(BaseModel):
    id: uuid.UUID | None = None
    name: str
    win_probability: int | None = None


class PipelineUpdate(BaseModel):
    name: str | None = None
    is_default: bool | None = None
    stages: list[StageInput] | None = None


class ContactBrief(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str | None = None
    email: str | None = None
    company: str | None = None
    source: str | None = None
    tags: list[str] = []
    dnc: bool = False


class OpportunityCard(BaseModel):
    id: uuid.UUID
    title: str | None = None
    value: float | None = None
    status: str
    position: int
    contact: ContactBrief | None = None
    forecast_probability: float | None = None
    lost_reason_id: uuid.UUID | None = None


class BoardStage(BaseModel):
    id: uuid.UUID
    name: str
    position: int
    opportunities: list[OpportunityCard] = []
    win_probability: int | None = None
    weighted_forecast: float | None = None


class BoardOut(BaseModel):
    pipeline: PipelineOut
    stages: list[BoardStage]
    weighted_forecast_total: float | None = None


class OpportunityCreate(BaseModel):
    contact_id: uuid.UUID
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    title: str | None = None
    value: float | None = None


class OpportunityUpdate(BaseModel):
    stage_id: uuid.UUID | None = None
    position: int | None = None
    title: str | None = None
    value: float | None = None
    status: str | None = None
    forecast_probability: float | None = None
    lost_reason_id: uuid.UUID | None = None


class OpportunityOut(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    title: str | None = None
    value: float | None = None
    status: str
    position: int
    forecast_probability: float | None = None
    lost_reason_id: uuid.UUID | None = None


class LostReasonOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    position: int


class LostReasonCreate(BaseModel):
    name: str
    position: int | None = None


class LostReasonUpdate(BaseModel):
    name: str | None = None
    position: int | None = None


def _contact_full_name(contact: Contact | None) -> str:
    if contact is None:
        return "Unknown"
    parts = [part for part in (contact.first_name, contact.last_name) if part]
    return " ".join(parts) if parts else contact.phone or "Unknown"


def _opportunity_out(opp: Opportunity) -> OpportunityOut:
    return OpportunityOut(
        id=opp.id,
        contact_id=opp.contact_id,
        pipeline_id=opp.pipeline_id,
        stage_id=opp.stage_id,
        title=opp.title,
        value=float(opp.value) if opp.value is not None else None,
        status=opp.status,
        position=opp.position,
        forecast_probability=float(opp.forecast_probability)
        if opp.forecast_probability is not None
        else None,
        lost_reason_id=opp.lost_reason_id,
    )


def _board_out(snapshot) -> BoardOut:
    stage_prob = {stage.id: stage for stage in snapshot.pipeline.stages}
    by_stage: dict[uuid.UUID, list[OpportunityCard]] = {}
    weighted_by_stage: dict[uuid.UUID, float] = {}
    for opp in snapshot.opportunities:
        contact = opp.contact
        card = OpportunityCard(
            id=opp.id,
            title=opp.title,
            value=float(opp.value) if opp.value is not None else None,
            status=opp.status,
            position=opp.position,
            contact=ContactBrief(
                id=contact.id,
                full_name=_contact_full_name(contact),
                phone=contact.phone,
                email=contact.email,
                company=contact.company,
                source=contact.source,
                tags=list(contact.tags or []),
                dnc=bool(contact.dnc),
            )
            if contact is not None
            else None,
        )
        if snapshot.forecast_on:
            prob = effective_probability(opp, stage_prob.get(opp.stage_id))
            card.forecast_probability = prob
            card.lost_reason_id = opp.lost_reason_id
            if opp.status == "open":
                weighted_by_stage[opp.stage_id] = weighted_by_stage.get(
                    opp.stage_id, 0.0
                ) + weighted_value(opp.value, prob)
        by_stage.setdefault(opp.stage_id, []).append(card)
    stages = [
        BoardStage(
            id=stage.id,
            name=stage.name,
            position=stage.position,
            opportunities=by_stage.get(stage.id, []),
            win_probability=stage.win_probability if snapshot.forecast_on else None,
            weighted_forecast=weighted_by_stage.get(stage.id, 0.0)
            if snapshot.forecast_on
            else None,
        )
        for stage in snapshot.pipeline.stages
    ]
    return BoardOut(
        pipeline=PipelineOut.model_validate(snapshot.pipeline),
        stages=stages,
        weighted_forecast_total=sum(weighted_by_stage.values()) if snapshot.forecast_on else None,
    )


@router.get("/pipelines", response_model=list[PipelineOut])
async def list_pipelines(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[Pipeline]:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).list_pipelines()


@router.post("/pipelines/reorder", response_model=list[PipelineOut])
async def reorder_pipelines(
    body: PipelineReorder,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[Pipeline]:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).reorder(body.pipeline_ids)


@router.post("/pipelines", response_model=PipelineOut, status_code=status.HTTP_201_CREATED)
async def create_pipeline(
    body: PipelineCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Pipeline:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).create(body.model_dump())


@router.patch("/pipelines/{pipeline_id}", response_model=PipelineOut)
async def update_pipeline(
    pipeline_id: uuid.UUID,
    body: PipelineUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Pipeline:
    data = body.model_dump(exclude_unset=True)
    if body.stages is not None:
        data["stages"] = [stage.model_dump() for stage in body.stages]
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).update(pipeline_id, data)


@router.delete("/pipelines/{pipeline_id}")
async def delete_pipeline(
    pipeline_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await pipeline_app(bind_scope(db, org)).delete(pipeline_id)
    return {"deleted": True, "id": str(pipeline_id)}


@router.post(
    "/pipelines/{pipeline_id}/duplicate",
    response_model=PipelineOut,
    status_code=status.HTTP_201_CREATED,
)
async def duplicate_pipeline(
    pipeline_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Pipeline:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).duplicate(pipeline_id)


@router.get("/pipelines/{pipeline_id}/board", response_model=BoardOut)
async def get_board(
    pipeline_id: uuid.UUID,
    assigned_to: uuid.UUID | None = Query(None),
    stage_id: uuid.UUID | None = Query(None),
    min_value: float | None = Query(None),
    max_value: float | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> BoardOut:
    with http_errors():
        snapshot = await pipeline_app(bind_scope(db, org)).board(
            pipeline_id,
            assigned_to=assigned_to,
            stage_id=stage_id,
            min_value=min_value,
            max_value=max_value,
            status_filter=status_filter,
        )
    return _board_out(snapshot)


@router.get("/opportunities", response_model=list[OpportunityOut])
async def list_opportunities(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0),
    status: str | None = Query(None),
    q: str | None = Query(None),
    pipeline_id: uuid.UUID | None = Query(None),
    stage_id: uuid.UUID | None = Query(None),
    contact_id: uuid.UUID | None = Query(None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[OpportunityOut]:
    with http_errors():
        opps = await pipeline_app(bind_scope(db, org)).list_opportunities(
            status=status,
            q=q,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            contact_id=contact_id,
            limit=limit,
            offset=offset,
        )
    return [_opportunity_out(opp) for opp in opps]


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityOut)
async def get_opportunity(
    opportunity_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> OpportunityOut:
    with http_errors():
        opp = await pipeline_app(bind_scope(db, org)).get_opportunity(opportunity_id)
    return _opportunity_out(opp)


@router.post("/opportunities", response_model=OpportunityOut, status_code=status.HTTP_201_CREATED)
async def create_opportunity(
    body: OpportunityCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> OpportunityOut:
    with http_errors():
        opp = await pipeline_app(bind_scope(db, org)).create_opportunity(body.model_dump())
    return _opportunity_out(opp)


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityOut)
async def update_opportunity(
    opportunity_id: uuid.UUID,
    body: OpportunityUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> OpportunityOut:
    with http_errors():
        opp = await pipeline_app(bind_scope(db, org)).update_opportunity(
            opportunity_id, body.model_dump(exclude_unset=True)
        )
    return _opportunity_out(opp)


@router.delete("/opportunities/{opportunity_id}")
async def delete_opportunity(
    opportunity_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await pipeline_app(bind_scope(db, org)).delete_opportunity(opportunity_id)
    return {"deleted": True, "id": str(opportunity_id)}


@router.get("/lost-reasons", response_model=list[LostReasonOut])
async def list_lost_reasons(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[LostReason]:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).list_lost_reasons()


@router.post("/lost-reasons", response_model=LostReasonOut, status_code=status.HTTP_201_CREATED)
async def create_lost_reason(
    body: LostReasonCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> LostReason:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).create_lost_reason(body.model_dump())


@router.patch("/lost-reasons/{reason_id}", response_model=LostReasonOut)
async def update_lost_reason(
    reason_id: uuid.UUID,
    body: LostReasonUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> LostReason:
    with http_errors():
        return await pipeline_app(bind_scope(db, org)).update_lost_reason(
            reason_id, body.model_dump(exclude_unset=True)
        )


@router.delete("/lost-reasons/{reason_id}")
async def delete_lost_reason(
    reason_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await pipeline_app(bind_scope(db, org)).delete_lost_reason(reason_id)
    return {"deleted": True, "id": str(reason_id)}


enforce_module(router, "opportunities")
