from __future__ import annotations
import logging
import uuid
from dataclasses import dataclass
from typing import Any
from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload
from src.core.models.crm import Contact, LostReason, Opportunity, Pipeline, Stage
from src.core.scope import Scope
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.automations import emit_event
from src.services.feature_flags import flag_enabled
from src.services.forecast import terminal_status_for_stage
from src.services.timeline import record

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BoardSnapshot:
    pipeline: Pipeline
    opportunities: list[Opportunity]
    forecast_on: bool


class PipelineWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list_pipelines(self) -> list[Pipeline]:
        return list(
            (
                await self.db.execute(
                    self.scope.select(Pipeline)
                    .options(selectinload(Pipeline.stages))
                    .order_by(Pipeline.position, Pipeline.created_at)
                )
            )
            .scalars()
            .all()
        )

    async def reorder(self, pipeline_ids: list[uuid.UUID]) -> list[Pipeline]:
        existing = (
            (
                await self.db.execute(
                    select(Pipeline.id).where(Pipeline.org_id == self.scope.organization_id)
                )
            )
            .scalars()
            .all()
        )
        if set(existing) != set(pipeline_ids) or len(pipeline_ids) != len(existing):
            raise InvalidInput(
                "pipeline_ids must list every one of the org's pipelines exactly once"
            )
        for position, pipeline_id in enumerate(pipeline_ids):
            await self.db.execute(
                update(Pipeline)
                .where(Pipeline.id == pipeline_id, Pipeline.org_id == self.scope.organization_id)
                .values(position=position)
            )
        await self.db.flush()
        return await self.list_pipelines()

    async def create(self, data: dict[str, Any]) -> Pipeline:
        if data.get("is_default"):
            await self.db.execute(
                update(Pipeline)
                .where(Pipeline.org_id == self.scope.organization_id)
                .values(is_default=False)
            )
        pipeline_count = (
            await self.db.execute(
                select(func.count())
                .select_from(Pipeline)
                .where(Pipeline.org_id == self.scope.organization_id)
            )
        ).scalar_one()
        pipeline = Pipeline(
            org_id=self.scope.organization_id,
            name=data["name"],
            is_default=bool(data.get("is_default")),
            position=pipeline_count,
        )
        self.db.add(pipeline)
        await self.db.flush()
        for position, stage_name in enumerate(data.get("stages") or []):
            self.db.add(
                Stage(
                    org_id=self.scope.organization_id,
                    pipeline_id=pipeline.id,
                    name=stage_name,
                    position=position,
                )
            )
        await self.db.flush()
        return await self._load_pipeline(pipeline.id)

    async def update(self, pipeline_id: uuid.UUID, data: dict[str, Any]) -> Pipeline:
        pipeline = await self._load_pipeline(pipeline_id)
        if data.get("is_default") is True:
            await self.db.execute(
                update(Pipeline)
                .where(Pipeline.org_id == self.scope.organization_id, Pipeline.id != pipeline_id)
                .values(is_default=False)
            )
            pipeline.is_default = True
        elif data.get("is_default") is False:
            pipeline.is_default = False
        if data.get("name") is not None:
            pipeline.name = data["name"]
        if data.get("stages") is not None:
            existing = {stage.id: stage for stage in pipeline.stages}
            kept_ids: set[uuid.UUID] = set()
            for position, desired in enumerate(data["stages"]):
                stage_id = desired.get("id")
                if stage_id is not None and stage_id in existing:
                    stage = existing[stage_id]
                    stage.name = desired["name"]
                    stage.position = position
                    if desired.get("win_probability") is not None:
                        stage.win_probability = desired["win_probability"]
                    kept_ids.add(stage_id)
                else:
                    self.db.add(
                        Stage(
                            org_id=self.scope.organization_id,
                            pipeline_id=pipeline.id,
                            name=desired["name"],
                            position=position,
                            win_probability=desired.get("win_probability"),
                        )
                    )
            for stage_id, stage in existing.items():
                if stage_id not in kept_ids:
                    await self.db.delete(stage)
        await self.db.flush()
        return await self._load_pipeline(pipeline_id)

    async def delete(self, pipeline_id: uuid.UUID) -> None:
        pipeline = (
            await self.db.execute(self.scope.select(Pipeline).where(Pipeline.id == pipeline_id))
        ).scalar_one_or_none()
        if pipeline is None:
            raise NotFound("Pipeline not found")
        await self.db.delete(pipeline)
        await self.db.flush()

    async def duplicate(self, pipeline_id: uuid.UUID) -> Pipeline:
        source = await self._load_pipeline(pipeline_id)
        pipeline_count = (
            await self.db.execute(
                select(func.count())
                .select_from(Pipeline)
                .where(Pipeline.org_id == self.scope.organization_id)
            )
        ).scalar_one()
        clone = Pipeline(
            org_id=self.scope.organization_id,
            name=f"{source.name} (copy)",
            is_default=False,
            position=pipeline_count,
        )
        self.db.add(clone)
        await self.db.flush()
        for stage in sorted(source.stages, key=lambda item: item.position):
            self.db.add(
                Stage(
                    org_id=self.scope.organization_id,
                    pipeline_id=clone.id,
                    name=stage.name,
                    position=stage.position,
                )
            )
        await self.db.flush()
        return await self._load_pipeline(clone.id)

    async def board(
        self,
        pipeline_id: uuid.UUID,
        *,
        assigned_to: uuid.UUID | None,
        stage_id: uuid.UUID | None,
        min_value: float | None,
        max_value: float | None,
        status_filter: str | None,
    ) -> BoardSnapshot:
        pipeline = (
            await self.db.execute(
                self.scope.select(Pipeline)
                .where(Pipeline.id == pipeline_id)
                .options(selectinload(Pipeline.stages))
            )
        ).scalar_one_or_none()
        if pipeline is None:
            raise NotFound("Pipeline not found")
        statement = (
            select(Opportunity)
            .where(
                Opportunity.org_id == self.scope.organization_id,
                Opportunity.pipeline_id == pipeline_id,
            )
            .options(selectinload(Opportunity.contact))
            .order_by(Opportunity.position)
        )
        if assigned_to is not None:
            statement = statement.where(Opportunity.assigned_to == assigned_to)
        if stage_id is not None:
            statement = statement.where(Opportunity.stage_id == stage_id)
        if min_value is not None:
            statement = statement.where(Opportunity.value >= min_value)
        if max_value is not None:
            statement = statement.where(Opportunity.value <= max_value)
        if status_filter is not None:
            statement = statement.where(Opportunity.status == status_filter)
        statement = self.scope.restrict(statement, Opportunity)
        opportunities = list((await self.db.execute(statement)).scalars().all())
        return BoardSnapshot(
            pipeline=pipeline,
            opportunities=opportunities,
            forecast_on=flag_enabled(
                getattr(self.scope.organization, "settings", None), "opportunities.forecast"
            ),
        )

    def _owner_for_new_opportunity(self, requested):
        if not self.scope.viewer.restricts_assigned_data:
            return requested
        if requested is not None and requested != self.scope.viewer.assignment_user_id:
            raise InvalidInput("assigned_to must be your own user id")
        return self.scope.viewer.assignment_user_id

    def _opportunity_reads(self):
        return self.scope.select(Opportunity)

    async def list_opportunities(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        pipeline_id: uuid.UUID | None = None,
        stage_id: uuid.UUID | None = None,
        contact_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Opportunity]:
        statement = self._opportunity_reads()
        if status is not None:
            statement = statement.where(Opportunity.status == status)
        if pipeline_id is not None:
            statement = statement.where(Opportunity.pipeline_id == pipeline_id)
        if stage_id is not None:
            statement = statement.where(Opportunity.stage_id == stage_id)
        if contact_id is not None:
            statement = statement.where(Opportunity.contact_id == contact_id)
        if q:
            statement = statement.where(Opportunity.title.ilike(f"%{q}%"))
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        statement = statement.order_by(Opportunity.created_at.desc()).limit(limit).offset(offset)
        return list((await self.db.execute(statement)).scalars().all())

    async def get_opportunity(self, opportunity_id: uuid.UUID) -> Opportunity:
        opp = (
            await self.db.execute(self._opportunity_reads().where(Opportunity.id == opportunity_id))
        ).scalar_one_or_none()
        if opp is None:
            raise NotFound("Opportunity not found")
        return opp

    async def create_opportunity(self, data: dict[str, Any]) -> Opportunity:
        contact = (
            await self.db.execute(
                self.scope.select(Contact).where(Contact.id == data["contact_id"])
            )
        ).scalar_one_or_none()
        if contact is None:
            raise NotFound("Contact not found")
        pipeline = (
            await self.db.execute(
                self.scope.select(Pipeline).where(Pipeline.id == data["pipeline_id"])
            )
        ).scalar_one_or_none()
        if pipeline is None:
            raise NotFound("Pipeline not found")
        stage = (
            await self.db.execute(
                select(Stage).where(
                    Stage.id == data["stage_id"],
                    Stage.org_id == self.scope.organization_id,
                    Stage.pipeline_id == data["pipeline_id"],
                )
            )
        ).scalar_one_or_none()
        if stage is None:
            raise NotFound("Stage not found")
        count = (
            await self.db.execute(
                select(func.count())
                .select_from(Opportunity)
                .where(
                    Opportunity.org_id == self.scope.organization_id,
                    Opportunity.stage_id == data["stage_id"],
                )
            )
        ).scalar_one()
        opp = Opportunity(
            org_id=self.scope.organization_id,
            contact_id=data["contact_id"],
            pipeline_id=data["pipeline_id"],
            stage_id=data["stage_id"],
            title=data.get("title"),
            value=data.get("value"),
            position=count,
            assigned_to=self._owner_for_new_opportunity(data.get("assigned_to")),
        )
        self.db.add(opp)
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=opp.contact_id,
            kind="opportunity_created",
            body=opp.title or "Opportunity",
            actor=self.scope.actor,
            meta={
                "opportunity_id": str(opp.id),
                "pipeline_id": str(opp.pipeline_id),
                "stage_id": str(opp.stage_id),
                "stage_name": stage.name,
                "value": float(opp.value) if opp.value is not None else None,
            },
        )
        if flag_enabled(getattr(self.scope.organization, "settings", None), "objects.associations"):
            try:
                from src.services.customer_relationships import associations as association_app

                async with self.db.begin_nested():
                    await association_app(self.scope).record(
                        object_key_a="opportunity",
                        record_a=opp.id,
                        object_key_b="contact",
                        record_b=opp.contact_id,
                        association_type="primary_contact",
                    )
            except Exception as exc:
                logger.warning("associations.opp_contact_failed %s", str(exc)[:200])
        return opp

    async def update_opportunity(
        self, opportunity_id: uuid.UUID, data: dict[str, Any]
    ) -> Opportunity:
        opp = (
            await self.db.execute(
                self.scope.select(Opportunity).where(Opportunity.id == opportunity_id)
            )
        ).scalar_one_or_none()
        if opp is None:
            raise NotFound("Opportunity not found")
        old_status = opp.status
        old_stage_id = opp.stage_id
        new_stage: Stage | None = None
        if data.get("stage_id") is not None and data["stage_id"] != opp.stage_id:
            new_stage = (
                await self.db.execute(
                    select(Stage).where(
                        Stage.id == data["stage_id"],
                        Stage.org_id == self.scope.organization_id,
                        Stage.pipeline_id == opp.pipeline_id,
                    )
                )
            ).scalar_one_or_none()
            if new_stage is None:
                raise NotFound("Stage not found in this pipeline")
            opp.stage_id = data["stage_id"]
        if data.get("position") is not None:
            opp.position = data["position"]
        if data.get("title") is not None:
            opp.title = data["title"]
        if data.get("value") is not None:
            opp.value = data["value"]
        if data.get("forecast_probability") is not None:
            opp.forecast_probability = data["forecast_probability"]
        moved = new_stage is not None and new_stage.id != old_stage_id
        old_stage = (
            (
                await self.db.execute(
                    select(Stage).where(
                        Stage.id == old_stage_id, Stage.org_id == self.scope.organization_id
                    )
                )
            ).scalar_one_or_none()
            if moved
            else None
        )
        moving_to_lost = (
            moved and new_stage is not None and (new_stage.name.strip().lower() == "lost")
        )
        is_lost = data.get("status") == "lost" or moving_to_lost
        if (
            flag_enabled(
                getattr(self.scope.organization, "settings", None), "opportunities.lost_reasons"
            )
            and is_lost
        ):
            reason_id = (
                data["lost_reason_id"]
                if data.get("lost_reason_id") is not None
                else opp.lost_reason_id
            )
            if reason_id is None:
                raise InvalidInput("A lost_reason_id is required when marking an opportunity lost")
            reason = (
                await self.db.execute(
                    select(LostReason).where(
                        LostReason.id == reason_id, LostReason.org_id == self.scope.organization_id
                    )
                )
            ).scalar_one_or_none()
            if reason is None:
                raise InvalidInput("lost_reason_id not found for this org")
            opp.lost_reason_id = reason_id
        elif data.get("lost_reason_id") is not None:
            opp.lost_reason_id = data["lost_reason_id"]
        if data.get("status") is not None:
            opp.status = data["status"]
        elif moved and new_stage is not None:
            coupled = terminal_status_for_stage(new_stage.name)
            if coupled is not None:
                opp.status = coupled
            elif old_stage is not None and terminal_status_for_stage(old_stage.name) is not None:
                opp.status = "open"
        await self.db.flush()
        is_won = opp.status == "won" and old_status != "won"
        if moved:
            await record(
                self.db,
                org_id=self.scope.organization_id,
                contact_id=opp.contact_id,
                kind="stage_changed",
                body=new_stage.name if new_stage else "",
                actor=self.scope.actor,
                meta={
                    "opportunity_id": str(opp.id),
                    "old_stage": old_stage.name if old_stage else None,
                    "new_stage": new_stage.name if new_stage else None,
                    "won": is_won,
                },
            )
            try:
                await emit_event(
                    self.db,
                    org_id=self.scope.organization_id,
                    event="stage_changed",
                    data={
                        "contact_id": str(opp.contact_id) if opp.contact_id else None,
                        "opportunity_id": str(opp.id),
                        "old_stage": old_stage.name if old_stage else None,
                        "new_stage": new_stage.name if new_stage else None,
                        "won": is_won,
                    },
                )
            except Exception:
                logger.warning("automations.stage_changed_emit_failed opp=%s", opp.id)
        if is_won:
            await self._fire_won(opp, new_stage)
        return opp

    async def delete_opportunity(self, opportunity_id: uuid.UUID) -> None:
        opp = (
            await self.db.execute(
                self.scope.select(Opportunity).where(Opportunity.id == opportunity_id)
            )
        ).scalar_one_or_none()
        if opp is None:
            raise NotFound("Opportunity not found")
        await self.db.delete(opp)
        await self.db.flush()

    async def list_lost_reasons(self) -> list[LostReason]:
        return list(
            (
                await self.db.execute(
                    self.scope.select(LostReason).order_by(LostReason.position, LostReason.name)
                )
            )
            .scalars()
            .all()
        )

    async def create_lost_reason(self, data: dict[str, Any]) -> LostReason:
        name = (data.get("name") or "").strip()
        if not name:
            raise InvalidInput("name is required")
        existing = (
            await self.db.execute(
                select(LostReason).where(
                    LostReason.org_id == self.scope.organization_id, LostReason.name == name
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise Conflict("A lost reason with that name already exists")
        if data.get("position") is not None:
            position = data["position"]
        else:
            position = (
                await self.db.execute(
                    select(func.count())
                    .select_from(LostReason)
                    .where(LostReason.org_id == self.scope.organization_id)
                )
            ).scalar_one()
        reason = LostReason(org_id=self.scope.organization_id, name=name, position=position)
        self.db.add(reason)
        await self.db.flush()
        return reason

    async def update_lost_reason(self, reason_id: uuid.UUID, data: dict[str, Any]) -> LostReason:
        reason = (
            await self.db.execute(self.scope.select(LostReason).where(LostReason.id == reason_id))
        ).scalar_one_or_none()
        if reason is None:
            raise NotFound("Lost reason not found")
        if data.get("name") is not None:
            name = data["name"].strip()
            if not name:
                raise InvalidInput("name cannot be blank")
            clash = (
                await self.db.execute(
                    select(LostReason).where(
                        LostReason.org_id == self.scope.organization_id,
                        LostReason.name == name,
                        LostReason.id != reason_id,
                    )
                )
            ).scalar_one_or_none()
            if clash is not None:
                raise Conflict("A lost reason with that name already exists")
            reason.name = name
        if data.get("position") is not None:
            reason.position = data["position"]
        await self.db.flush()
        return reason

    async def delete_lost_reason(self, reason_id: uuid.UUID) -> None:
        reason = (
            await self.db.execute(self.scope.select(LostReason).where(LostReason.id == reason_id))
        ).scalar_one_or_none()
        if reason is None:
            raise NotFound("Lost reason not found")
        await self.db.delete(reason)
        await self.db.flush()

    async def _load_pipeline(self, pipeline_id: uuid.UUID) -> Pipeline:
        pipeline = (
            await self.db.execute(
                self.scope.select(Pipeline)
                .where(Pipeline.id == pipeline_id)
                .options(selectinload(Pipeline.stages))
            )
        ).scalar_one_or_none()
        if pipeline is None:
            raise NotFound("Pipeline not found")
        return pipeline

    async def _fire_won(self, opp: Opportunity, stage: Stage | None) -> None:
        await self.db.refresh(opp)
        try:
            await emit_event(
                self.db,
                org_id=self.scope.organization_id,
                event="opportunity_won",
                data={
                    "contact_id": str(opp.contact_id),
                    "opportunity_id": str(opp.id),
                    "stage": stage.name if stage else None,
                    "value": float(opp.value) if opp.value is not None else None,
                },
            )
        except Exception:
            logger.warning("automations.opportunity_won_emit_failed opp=%s", opp.id)
