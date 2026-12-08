from __future__ import annotations
import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.beachhead import (
    FUNNEL_EVENT_CLIENT_KINDS,
    FUNNEL_RULE_ACTIONS,
    FUNNEL_STATUSES,
    FUNNEL_STEP_KINDS,
    Funnel,
    FunnelLogicRule,
    FunnelSession,
    FunnelStep,
)
from src.core.models.crm import Contact
from src.core.preview_tokens import (
    FUNNEL_PREVIEW_TTL,
    PreviewTokenUnavailableError,
    Valid,
    mint,
    verify,
)
from src.core.scope import Scope
from src.services import funnel_blocks, funnel_metrics, funnel_templates
from src.services import funnels as svc
from src.services._errors import Conflict, InvalidInput, NotFound, ServiceUnavailable

logger = logging.getLogger(__name__)
_EVENT_DEVICE_WHITELIST = ("mobile", "desktop", "tablet")


async def _require_funnel(db: AsyncSession, org_id: uuid.UUID, funnel_id: uuid.UUID) -> Funnel:
    funnel = await svc.load_funnel(db, funnel_id, org_id=org_id)
    if funnel is None:
        raise NotFound("funnel not found")
    return funnel


def _validate_kind(kind: str) -> str:
    if kind not in FUNNEL_STEP_KINDS:
        raise InvalidInput(f"kind must be one of {FUNNEL_STEP_KINDS}")
    return kind


def _validate_action(action: str) -> str:
    if action not in FUNNEL_RULE_ACTIONS:
        raise InvalidInput(f"action must be one of {FUNNEL_RULE_ACTIONS}")
    return action


def _enforce_page_invariant(config: dict | None) -> None:
    if not config or config.get("v") != 2:
        return
    errors = funnel_blocks.validate_page(config)
    if funnel_blocks.answer_block_count(config) > 1:
        raise InvalidInput("a page may have at most 1 answer block")
    unknown = [e for e in errors if "unknown block type" in e]
    if unknown:
        raise InvalidInput("; ".join(unknown))


def _demo_spec() -> dict:
    return {
        "name": "Home-Service Quiz (demo)",
        "score_threshold": 10,
        "steps": [
            {
                "key": "service",
                "kind": "question",
                "config": {
                    "key": "service",
                    "question": "What do you need help with?",
                    "options": [
                        {"value": "emergency", "label": "Emergency / urgent", "icon": "bolt"},
                        {"value": "routine", "label": "Routine service", "icon": "calendar"},
                        {"value": "diy", "label": "Just researching / DIY", "icon": "info"},
                    ],
                },
            },
            {
                "key": "budget",
                "kind": "question",
                "config": {
                    "key": "budget",
                    "question": "What's your budget?",
                    "options": [
                        {"value": "under_500", "label": "Under $500"},
                        {"value": "500_2000", "label": "$500 - $2,000"},
                        {"value": "over_2000", "label": "Over $2,000"},
                    ],
                },
            },
            {
                "key": "info",
                "kind": "content",
                "config": {
                    "headline": "Great - last step",
                    "body": "Tell us where to send your quote.",
                    "cta": "Continue",
                },
            },
            {
                "key": "capture",
                "kind": "capture",
                "config": {
                    "headline": "Get your free quote",
                    "fields": ["first_name", "email", "phone"],
                    "cta": "Get my quote",
                },
            },
            {
                "key": "result",
                "kind": "result",
                "config": {
                    "headline": "You're all set!",
                    "body": "A specialist will reach out shortly with your quote.",
                },
            },
        ],
        "rules": [
            {
                "from": "service",
                "condition": {"op": "eq", "value": "emergency"},
                "action": "goto_step",
                "target": "capture",
            },
            {
                "from": "service",
                "condition": {"op": "eq", "value": "emergency"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "service",
                "condition": {"op": "eq", "value": "emergency"},
                "action": "tag",
                "meta": {"tag": "urgent"},
            },
            {
                "from": "service",
                "condition": {"op": "eq", "value": "routine"},
                "action": "set_score",
                "score_delta": 5,
            },
            {"from": "service", "condition": {"op": "eq", "value": "diy"}, "action": "disqualify"},
            {
                "from": "budget",
                "condition": {"op": "eq", "value": "500_2000"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "budget",
                "condition": {"op": "eq", "value": "over_2000"},
                "action": "set_score",
                "score_delta": 20,
            },
        ],
    }


class FunnelWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _require(self, funnel_id: uuid.UUID) -> Funnel:
        return await _require_funnel(self.db, self.scope.organization_id, funnel_id)

    async def _detail(self, funnel: Funnel) -> dict[str, Any]:
        steps = await svc.load_steps(self.db, funnel.id)
        rules = await svc.load_rules(self.db, funnel.id)
        return svc.serialize_funnel(funnel, steps=steps, rules=rules)

    async def list(self) -> list[dict[str, Any]]:
        funnels = (
            (
                await self.db.execute(
                    select(Funnel)
                    .where(Funnel.org_id == self.scope.organization_id)
                    .order_by(Funnel.created_at.desc())
                    .limit(200)
                )
            )
            .scalars()
            .all()
        )
        out: list[dict] = []
        for funnel in funnels:
            steps = await self.db.scalar(
                select(func.count(FunnelStep.id)).where(FunnelStep.funnel_id == funnel.id)
            )
            rules = await self.db.scalar(
                select(func.count(FunnelLogicRule.id)).where(FunnelLogicRule.funnel_id == funnel.id)
            )
            sessions = await self.db.scalar(
                select(func.count(FunnelSession.id)).where(
                    FunnelSession.funnel_id == funnel.id,
                    FunnelSession.org_id == self.scope.organization_id,
                    or_(
                        FunnelSession.meta.is_(None),
                        ~FunnelSession.meta.contains({"preview": True}),
                    ),
                )
            )
            row = svc.serialize_funnel(funnel)
            row.update(
                {
                    "step_count": int(steps or 0),
                    "rule_count": int(rules or 0),
                    "session_count": int(sessions or 0),
                }
            )
            out.append(row)
        return out

    async def create(
        self,
        *,
        slug: str,
        name: str,
        template_kind: str | None,
        theme: dict | None,
        score_threshold: int | None,
    ) -> dict[str, Any]:
        dupe = (
            await self.db.execute(
                select(Funnel.id).where(
                    Funnel.org_id == self.scope.organization_id, Funnel.slug == slug
                )
            )
        ).scalar_one_or_none()
        if dupe:
            raise Conflict("a funnel with that slug already exists")
        meta: dict = {}
        if score_threshold is not None:
            meta["score_threshold"] = int(score_threshold)
        funnel = Funnel(
            org_id=self.scope.organization_id,
            slug=slug,
            name=name,
            template_kind=template_kind,
            theme=theme or None,
            status="draft",
            meta=meta or None,
        )
        self.db.add(funnel)
        await self.db.flush()
        return svc.serialize_funnel(funnel, steps=[], rules=[])

    async def templates(self) -> list[dict[str, Any]]:
        return funnel_templates.list_templates()

    async def create_from_template(
        self, *, template_key: str, name: str | None, slug: str | None
    ) -> dict[str, Any]:
        spec = funnel_templates.get_template(template_key)
        if spec is None:
            raise NotFound("template not found")
        funnel = await svc.instantiate_template(
            self.db, self.scope.organization_id, spec, name=name, slug=slug
        )
        return await self._detail(funnel)

    async def metrics_summary(self, *, days: int) -> list[dict[str, Any]]:
        return await funnel_metrics.metrics_summary(
            self.db, org_id=self.scope.organization_id, days=days
        )

    async def get_host_slug(self) -> dict[str, Any]:
        return {"host_slug": await svc.get_host_slug(self.db, self.scope.organization_id)}

    async def set_host_slug(self, slug: str) -> dict[str, Any]:
        ok, result = await svc.set_host_slug(self.db, self.scope.organization_id, slug)
        if not ok:
            if result == "collision":
                raise Conflict("that host slug is already in use")
            raise InvalidInput(
                "host slug must be a DNS label (lowercase letters, digits, hyphens; 1-63 chars)"
            )
        return {"host_slug": result}

    async def get(self, funnel_id: uuid.UUID) -> dict[str, Any]:
        return await self._detail(await self._require(funnel_id))

    async def update(self, funnel_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        if "slug" in data and data["slug"] != funnel.slug:
            dupe = (
                await self.db.execute(
                    select(Funnel.id).where(
                        Funnel.org_id == self.scope.organization_id,
                        Funnel.slug == data["slug"],
                        Funnel.id != funnel.id,
                    )
                )
            ).scalar_one_or_none()
            if dupe:
                raise Conflict("a funnel with that slug already exists")
            funnel.slug = data["slug"]
        if "name" in data:
            funnel.name = data["name"]
        if "status" in data:
            if data["status"] not in FUNNEL_STATUSES:
                raise InvalidInput(f"status must be one of {FUNNEL_STATUSES}")
            funnel.status = data["status"]
        if "theme" in data:
            funnel.theme = data["theme"]
        if "meta" in data and data["meta"] is not None:
            merged = dict(funnel.meta or {})
            merged.update(data["meta"])
            funnel.meta = merged
        if "score_threshold" in data and data["score_threshold"] is not None:
            meta = dict(funnel.meta or {})
            meta["score_threshold"] = int(data["score_threshold"])
            funnel.meta = meta
        await self.db.flush()
        return await self._detail(funnel)

    async def delete(self, funnel_id: uuid.UUID) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        await self.db.delete(funnel)
        await self.db.flush()
        return {"deleted": True, "id": str(funnel_id)}

    async def duplicate(self, funnel_id: uuid.UUID) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        steps = await svc.load_steps(self.db, funnel.id)
        rules = await svc.load_rules(self.db, funnel.id)
        new_slug = await svc._unique_slug(self.db, self.scope.organization_id, funnel.slug)
        clone = Funnel(
            org_id=self.scope.organization_id,
            slug=new_slug,
            name=f"{funnel.name} (copy)",
            template_kind=funnel.template_kind,
            theme=funnel.theme,
            status="draft",
            meta=dict(funnel.meta or {}) or None,
        )
        self.db.add(clone)
        await self.db.flush()
        id_map: dict[str, uuid.UUID] = {}
        for step in steps:
            cloned = FunnelStep(
                org_id=self.scope.organization_id,
                funnel_id=clone.id,
                order_index=step.order_index,
                kind=step.kind,
                config=dict(step.config or {}),
                score_weights=dict(step.score_weights) if step.score_weights else None,
            )
            self.db.add(cloned)
            await self.db.flush()
            id_map[str(step.id)] = cloned.id
        for rule in rules:
            self.db.add(
                FunnelLogicRule(
                    org_id=self.scope.organization_id,
                    funnel_id=clone.id,
                    from_step_id=id_map.get(str(rule.from_step_id)) if rule.from_step_id else None,
                    condition=dict(rule.condition or {}),
                    action=rule.action,
                    target_step_id=id_map.get(str(rule.target_step_id))
                    if rule.target_step_id
                    else None,
                    score_delta=rule.score_delta,
                    meta=dict(rule.meta) if rule.meta else None,
                )
            )
        await self.db.flush()
        return await self._detail(clone)

    async def create_step(self, funnel_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        kind = _validate_kind(data["kind"])
        _enforce_page_invariant(data.get("config"))
        order_index = data.get("order_index")
        if order_index is None:
            last = await self.db.scalar(
                select(func.coalesce(func.max(FunnelStep.order_index), -1)).where(
                    FunnelStep.funnel_id == funnel.id
                )
            )
            order_index = (int(last) if last is not None else -1) + 1
        step = FunnelStep(
            org_id=self.scope.organization_id,
            funnel_id=funnel.id,
            order_index=order_index,
            kind=kind,
            config=data.get("config") or {},
            score_weights=data.get("score_weights") or None,
        )
        self.db.add(step)
        await self.db.flush()
        return svc.step_to_dict(step)

    async def reorder_steps(
        self, funnel_id: uuid.UUID, ordered_ids: list[uuid.UUID]
    ) -> dict[str, Any]:
        await self._require(funnel_id)
        steps = await svc.load_steps(self.db, funnel_id)
        existing = {str(step.id): step for step in steps}
        wanted = [str(item) for item in ordered_ids]
        if set(wanted) != set(existing) or len(wanted) != len(existing):
            raise InvalidInput(
                "ordered_ids must be exactly the funnel's step ids (no partial/foreign ids)"
            )
        for index, step_id in enumerate(wanted):
            existing[step_id].order_index = index
        await self.db.flush()
        out = await svc.load_steps(self.db, funnel_id)
        return {"ordered": [svc.step_to_dict(step) for step in out]}

    async def _require_step(self, funnel_id: uuid.UUID, step_id: uuid.UUID) -> FunnelStep:
        await self._require(funnel_id)
        step = (
            await self.db.execute(
                select(FunnelStep).where(
                    FunnelStep.id == step_id,
                    FunnelStep.funnel_id == funnel_id,
                    FunnelStep.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if step is None:
            raise NotFound("step not found")
        return step

    async def update_step(
        self, funnel_id: uuid.UUID, step_id: uuid.UUID, data: dict[str, Any]
    ) -> dict[str, Any]:
        step = await self._require_step(funnel_id, step_id)
        if "kind" in data and data["kind"] is not None:
            step.kind = _validate_kind(data["kind"])
        if "config" in data and data["config"] is not None:
            _enforce_page_invariant(data["config"])
            step.config = data["config"]
        if "score_weights" in data:
            step.score_weights = data["score_weights"]
        if "order_index" in data and data["order_index"] is not None:
            step.order_index = int(data["order_index"])
        await self.db.flush()
        return svc.step_to_dict(step)

    async def delete_step(self, funnel_id: uuid.UUID, step_id: uuid.UUID) -> dict[str, Any]:
        step = await self._require_step(funnel_id, step_id)
        await self.db.delete(step)
        await self.db.flush()
        return {"deleted": True, "id": str(step_id)}

    async def create_rule(self, funnel_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        action = _validate_action(data["action"])
        if action == "goto_step" and data.get("target_step_id") is None:
            raise InvalidInput("goto_step needs target_step_id")
        rule = FunnelLogicRule(
            org_id=self.scope.organization_id,
            funnel_id=funnel.id,
            from_step_id=data.get("from_step_id"),
            condition=data.get("condition") or {},
            action=action,
            target_step_id=data.get("target_step_id"),
            score_delta=int(data.get("score_delta") or 0),
            meta=data.get("meta") or None,
        )
        self.db.add(rule)
        await self.db.flush()
        return svc.rule_to_dict(rule)

    async def _require_rule(self, funnel_id: uuid.UUID, rule_id: uuid.UUID) -> FunnelLogicRule:
        await self._require(funnel_id)
        rule = (
            await self.db.execute(
                select(FunnelLogicRule).where(
                    FunnelLogicRule.id == rule_id,
                    FunnelLogicRule.funnel_id == funnel_id,
                    FunnelLogicRule.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if rule is None:
            raise NotFound("rule not found")
        return rule

    async def update_rule(
        self, funnel_id: uuid.UUID, rule_id: uuid.UUID, data: dict[str, Any]
    ) -> dict[str, Any]:
        rule = await self._require_rule(funnel_id, rule_id)
        if "action" in data and data["action"] is not None:
            rule.action = _validate_action(data["action"])
        if "from_step_id" in data:
            rule.from_step_id = data["from_step_id"]
        if "condition" in data and data["condition"] is not None:
            rule.condition = data["condition"]
        if "target_step_id" in data:
            rule.target_step_id = data["target_step_id"]
        if "score_delta" in data and data["score_delta"] is not None:
            rule.score_delta = int(data["score_delta"])
        if "meta" in data:
            rule.meta = data["meta"]
        await self.db.flush()
        return svc.rule_to_dict(rule)

    async def delete_rule(self, funnel_id: uuid.UUID, rule_id: uuid.UUID) -> dict[str, Any]:
        rule = await self._require_rule(funnel_id, rule_id)
        await self.db.delete(rule)
        await self.db.flush()
        return {"deleted": True, "id": str(rule_id)}

    async def list_sessions(self, funnel_id: uuid.UUID) -> list[dict[str, Any]]:
        await self._require(funnel_id)
        rows = (
            (
                await self.db.execute(
                    select(FunnelSession)
                    .where(
                        FunnelSession.funnel_id == funnel_id,
                        FunnelSession.org_id == self.scope.organization_id,
                        ~FunnelSession.meta.contains({"preview": True}),
                    )
                    .order_by(FunnelSession.created_at.desc())
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": str(session.id),
                "score": session.score,
                "qualified": session.qualified,
                "answers": session.answers or {},
                "captured_contact_id": str(session.captured_contact_id)
                if session.captured_contact_id
                else None,
                "completed_at": session.completed_at.isoformat() if session.completed_at else None,
                "created_at": session.created_at.isoformat() if session.created_at else None,
                "meta": session.meta or {},
            }
            for session in rows
        ]

    async def list_leads(self, funnel_id: uuid.UUID) -> list[dict[str, Any]]:
        await self._require(funnel_id)
        rows = (
            await self.db.execute(
                select(FunnelSession, Contact)
                .join(Contact, Contact.id == FunnelSession.captured_contact_id)
                .where(
                    FunnelSession.funnel_id == funnel_id,
                    FunnelSession.org_id == self.scope.organization_id,
                    FunnelSession.captured_contact_id.is_not(None),
                    or_(
                        FunnelSession.meta.is_(None),
                        ~FunnelSession.meta.contains({"preview": True}),
                    ),
                )
                .order_by(FunnelSession.created_at.desc())
                .limit(500)
            )
        ).all()
        out: list[dict] = []
        for session, contact in rows:
            out.append(
                {
                    "session_id": str(session.id),
                    "contact_id": str(contact.id),
                    "first_name": contact.first_name,
                    "last_name": contact.last_name,
                    "email": contact.email,
                    "phone": contact.phone,
                    "score": session.score,
                    "tier": (session.meta or {}).get("tier"),
                    "qualified": session.qualified,
                    "completed_at": session.completed_at.isoformat()
                    if session.completed_at
                    else None,
                    "created_at": session.created_at.isoformat() if session.created_at else None,
                }
            )
        return out

    async def metrics(self, funnel_id: uuid.UUID, *, days: int) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        steps = await svc.load_steps(self.db, funnel.id)
        return await funnel_metrics.funnel_metrics(
            self.db, org_id=self.scope.organization_id, funnel=funnel, steps=steps, days=days
        )

    async def seed_demo(self) -> dict[str, Any]:
        spec = _demo_spec()
        slug = await svc._unique_slug(self.db, self.scope.organization_id, "demo-quiz")
        funnel = Funnel(
            org_id=self.scope.organization_id,
            slug=slug,
            name=spec["name"],
            template_kind="branching_demo",
            status="published",
            meta={"score_threshold": spec["score_threshold"]},
        )
        self.db.add(funnel)
        await self.db.flush()
        key_to_id: dict[str, uuid.UUID] = {}
        for index, step_spec in enumerate(spec["steps"]):
            step = FunnelStep(
                org_id=self.scope.organization_id,
                funnel_id=funnel.id,
                order_index=index,
                kind=step_spec["kind"],
                config=step_spec["config"],
            )
            self.db.add(step)
            await self.db.flush()
            key_to_id[step_spec["key"]] = step.id
        for rule_spec in spec["rules"]:
            self.db.add(
                FunnelLogicRule(
                    org_id=self.scope.organization_id,
                    funnel_id=funnel.id,
                    from_step_id=key_to_id.get(rule_spec["from"]),
                    condition=rule_spec.get("condition") or {},
                    action=rule_spec["action"],
                    target_step_id=key_to_id.get(rule_spec["target"])
                    if rule_spec.get("target")
                    else None,
                    score_delta=int(rule_spec.get("score_delta") or 0),
                    meta=rule_spec.get("meta") or None,
                )
            )
        await self.db.flush()
        return await self._detail(funnel)

    async def mint_preview_token(
        self, funnel_id: uuid.UUID, *, user_id: uuid.UUID
    ) -> dict[str, Any]:
        funnel = await self._require(funnel_id)
        secret = getattr(settings, "funnel_preview_token_secret", "") or ""
        try:
            token = mint(funnel_id=funnel.id, org_id=funnel.org_id, secret=secret)
        except PreviewTokenUnavailableError as exc:
            raise ServiceUnavailable("preview signing not configured") from exc
        exp = int(token.split(":")[3])
        sig = token.rsplit(":", 1)[-1]
        logger.info(
            "funnel preview token minted funnel_id=%s org_id=%s user_id=%s exp=%s sig_fp=%s",
            funnel.id,
            funnel.org_id,
            user_id,
            exp,
            sig[:12],
        )
        return {
            "token": token,
            "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
            "expires_in": FUNNEL_PREVIEW_TTL,
            "preview_path": f"/f/{funnel.id}?preview_token={token}",
        }


class FunnelPublic:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _require_published(
        self, funnel_id: uuid.UUID, preview_token: str | None
    ) -> tuple[Funnel, bool]:
        funnel = await svc.load_funnel(self.db, funnel_id)
        if funnel is None:
            raise NotFound("funnel not found")
        if funnel.status == "published":
            return (funnel, False)
        secret = getattr(settings, "funnel_preview_token_secret", "") or ""
        result = verify(preview_token, secret=secret)
        if (
            isinstance(result, Valid)
            and result.funnel_id == funnel.id
            and (result.org_id == funnel.org_id)
        ):
            return (funnel, True)
        raise NotFound("funnel not found")

    async def _load_open_session(self, session_id: uuid.UUID) -> FunnelSession:
        session = await svc.load_session(self.db, session_id)
        if session is None:
            raise NotFound("session not found")
        return session

    async def resolve(self, host: str, slug: str) -> dict[str, Any]:
        funnel = await svc.resolve_by_host(self.db, host, slug)
        if funnel is None:
            raise NotFound("funnel not found")
        steps = await svc.load_steps(self.db, funnel.id)
        return await svc.public_funnel_payload(self.db, funnel, steps)

    async def get(
        self, funnel_id: uuid.UUID, *, preview_token: str | None
    ) -> tuple[dict[str, Any], bool]:
        funnel, is_preview = await self._require_published(funnel_id, preview_token)
        steps = await svc.load_steps(self.db, funnel.id)
        payload = await svc.public_funnel_payload(self.db, funnel, steps)
        return (payload, is_preview)

    async def start(
        self,
        funnel_id: uuid.UUID,
        *,
        preview_token: str | None,
        visitor_id: str | None,
        utm: dict | None,
        device: str | None,
        referrer: str | None,
        params: dict | None,
    ) -> dict[str, Any]:
        funnel, is_preview = await self._require_published(funnel_id, preview_token)
        steps = await svc.load_steps(self.db, funnel.id)
        session, first = await svc.start_session(
            self.db,
            funnel,
            steps,
            visitor_id=visitor_id,
            utm=utm,
            device=device,
            referrer=referrer,
            params=params,
            preview=is_preview,
        )
        return {"session_id": str(session.id), "step": svc.public_step(first), "score": 0}

    async def answer(
        self, session_id: uuid.UUID, *, step_id: uuid.UUID, value: str | list[str]
    ) -> dict[str, Any]:
        session = await self._load_open_session(session_id)
        if session.completed_at is not None:
            raise Conflict("session already completed")
        steps = await svc.load_steps(self.db, session.funnel_id)
        rules = await svc.load_rules(self.db, session.funnel_id)
        if not any((str(step.id) == str(step_id) for step in steps)):
            raise NotFound("step not in this funnel")
        return await svc.record_answer(
            self.db, session, steps, rules, step_id=str(step_id), value=value
        )

    async def capture(
        self,
        session_id: uuid.UUID,
        *,
        first_name: str | None,
        last_name: str | None,
        email: str | None,
        phone: str | None,
        company: str | None,
        test: bool,
    ) -> dict[str, Any]:
        session = await self._load_open_session(session_id)
        if not (email or phone):
            raise InvalidInput("email or phone is required to capture a lead")
        funnel = await svc.load_funnel(self.db, session.funnel_id)
        if funnel is None:
            raise NotFound("funnel not found")
        steps = await svc.load_steps(self.db, session.funnel_id)
        rules = await svc.load_rules(self.db, session.funnel_id)
        return await svc.capture_session(
            self.db,
            session,
            funnel,
            steps,
            rules,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            company=company,
            test=test,
        )

    async def complete(
        self,
        session_id: uuid.UUID,
        *,
        first_name: str | None,
        last_name: str | None,
        email: str | None,
        phone: str | None,
        company: str | None,
        utm: dict | None,
        test: bool,
    ) -> dict[str, Any]:
        session = await self._load_open_session(session_id)
        funnel = await svc.load_funnel(self.db, session.funnel_id)
        if funnel is None:
            raise NotFound("funnel not found")
        steps = await svc.load_steps(self.db, session.funnel_id)
        rules = await svc.load_rules(self.db, session.funnel_id)
        return await svc.complete_session(
            self.db,
            session,
            funnel,
            steps,
            rules,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            company=company,
            utm=utm,
            test=test,
        )

    async def record_events(self, session_id: uuid.UUID, events: list) -> None:
        session = await self._load_open_session(session_id)
        if not isinstance(events, list):
            raise InvalidInput("events must be a list")
        if len(events) > 25:
            raise InvalidInput("at most 25 events per batch")
        steps = await svc.load_steps(self.db, session.funnel_id)
        step_ids = {str(step.id) for step in steps}
        device = (session.meta or {}).get("device")
        for event in events:
            if not isinstance(event, dict):
                continue
            kind = event.get("kind")
            if kind not in FUNNEL_EVENT_CLIENT_KINDS:
                continue
            sid = event.get("step_id")
            step_uuid = None
            if sid is not None:
                if str(sid) not in step_ids:
                    continue
                step_uuid = uuid.UUID(str(sid))
            ev_device = event.get("device")
            if ev_device not in _EVENT_DEVICE_WHITELIST:
                ev_device = device
            await svc.record_event(
                self.db,
                org_id=session.org_id,
                funnel_id=session.funnel_id,
                kind=kind,
                session_id=session.id,
                step_id=step_uuid,
                device=ev_device,
                meta=None,
            )
        await self.db.flush()
