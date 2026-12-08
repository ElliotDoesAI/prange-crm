from __future__ import annotations
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.automation import ScheduledAction
from src.core.models.crm import Contact, Opportunity, Pipeline, Tenant

logger = logging.getLogger(__name__)
CONTROL_NODE_TYPES = ("if_else", "goto", "wait")
RESUME_MARKER = "_resume_workflow"
DEFERRED_ACTION_RETRY_HOURS = 1
MAX_WALK_STEPS = 500
_OPS = ("eq", "neq", "contains", "not_contains", "exists", "not_exists", "has", "not_has")
CONDITION_OPS = _OPS
CONDITION_FIELDS = ("tag", "pipeline_stage", "custom_field", "business_hours", "event_data")


@dataclass
class WorkflowContext:
    tags: list[str] = field(default_factory=list)
    stage: str | None = None
    custom: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    business_hours_open: bool = True


def _as_str(v: Any) -> str:
    return ("" if v is None else str(v)).strip().lower()


def evaluate_condition(cond: Any, ctx: WorkflowContext) -> bool:
    if not isinstance(cond, dict):
        return False
    field_kind = _as_str(cond.get("field"))
    op = _as_str(cond.get("op")) or "eq"
    want = cond.get("value")
    if field_kind == "tag":
        tags = {_as_str(t) for t in ctx.tags or []}
        present = _as_str(want) in tags
        if op in ("has", "eq"):
            return present
        if op in ("not_has", "neq"):
            return not present
        return present
    if field_kind == "business_hours":
        wants_open = _as_str(want) in ("", "open", "true", "yes", "1")
        if op in ("not_has", "neq", "is_not"):
            wants_open = not wants_open
        return ctx.business_hours_open == wants_open
    if field_kind == "pipeline_stage":
        actual = ctx.stage
    elif field_kind == "custom_field":
        actual = (ctx.custom or {}).get(str(cond.get("key") or want))
        if op in ("exists", "not_exists"):
            present = actual is not None and _as_str(actual) != ""
            return present if op == "exists" else not present
    elif field_kind == "event_data":
        actual = (ctx.data or {}).get(str(cond.get("key") or want))
        if op in ("exists", "not_exists"):
            present = actual is not None and _as_str(actual) != ""
            return present if op == "exists" else not present
    else:
        return False
    a, w = (_as_str(actual), _as_str(want))
    if op in ("eq", "has"):
        return a == w
    if op in ("neq", "not_has"):
        return a != w
    if op == "contains":
        return bool(w) and w in a
    if op == "not_contains":
        return not (bool(w) and w in a)
    if op == "exists":
        return a != ""
    if op == "not_exists":
        return a == ""
    return False


def evaluate_segment(segment: dict, ctx: WorkflowContext) -> bool:
    conds = segment.get("conditions") or []
    if not conds:
        return True
    logic = _as_str(segment.get("logic")) or "and"
    results = [evaluate_condition(c, ctx) for c in conds]
    return any(results) if logic == "or" else all(results)


@dataclass
class WalkPlan:
    actions: list[dict] = field(default_factory=list)
    action_keys: list[str] = field(default_factory=list)
    wait_node: dict | None = None
    resume_node: str | None = None
    ended: bool = False
    visited: list[str] = field(default_factory=list)
    error: str | None = None


def plan_execution(
    workflow: dict, ctx: WorkflowContext, *, start_node: str | None = None
) -> WalkPlan:
    plan = WalkPlan()
    nodes = workflow.get("nodes") or {}
    current = start_node or workflow.get("entry")
    steps = 0
    while current:
        steps += 1
        if steps > MAX_WALK_STEPS:
            plan.error = f"max walk steps ({MAX_WALK_STEPS}) exceeded - goto loop?"
            logger.warning("workflow_engine.walk.loop_guard wf=%s", workflow.get("id"))
            break
        node = nodes.get(current)
        if not isinstance(node, dict):
            plan.error = f"missing node '{current}'"
            break
        plan.visited.append(current)
        ntype = node.get("type")
        if ntype == "goto":
            target = node.get("target")
            if not target or target not in nodes:
                plan.error = f"goto '{current}' → missing target '{target}'"
                break
            current = target
            continue
        if ntype == "if_else":
            chosen = None
            for seg in node.get("segments") or []:
                if evaluate_segment(seg, ctx):
                    chosen = seg.get("next")
                    break
            if chosen is None:
                chosen = node.get("default_next")
            if not chosen:
                plan.ended = True
                break
            current = chosen
            continue
        if ntype == "wait":
            plan.wait_node = node
            plan.resume_node = node.get("next")
            return plan
        plan.actions.append(node)
        plan.action_keys.append(current)
        nxt = node.get("next")
        if not nxt:
            plan.ended = True
            break
        current = nxt
    return plan


async def _build_context(
    db: AsyncSession, *, tenant: Tenant, contact: Contact | None, data: dict
) -> WorkflowContext:
    tags: list[str] = []
    custom: dict[str, Any] = {}
    stage: str | None = None
    if contact is not None:
        tags = list(contact.tags or [])
        custom = dict(contact.custom or {})
        opp = (
            (
                await db.execute(
                    select(Opportunity).where(
                        Opportunity.org_id == tenant.org_id,
                        Opportunity.contact_id == contact.id,
                        Opportunity.status == "open",
                    )
                )
            )
            .scalars()
            .first()
        )
        if opp is not None:
            pipeline = (
                await db.execute(select(Pipeline).where(Pipeline.id == opp.pipeline_id))
            ).scalar_one_or_none()
            if pipeline is not None:
                stage = next((s.name for s in pipeline.stages if s.id == opp.stage_id), None)
    return WorkflowContext(
        tags=tags,
        stage=stage,
        custom=custom,
        data=data or {},
        business_hours_open=_business_hours_open(tenant),
    )


def _business_hours_open(tenant: Tenant, now: datetime | None = None) -> bool:
    try:
        cfg = ((tenant.agent_config or {}).get("scheduling") or {}).get("business_hours") or {}
        start = int(cfg.get("start", 9))
        end = int(cfg.get("end", 17))
        days = cfg.get("days") or [0, 1, 2, 3, 4]
        tzname = cfg.get("tz") or "UTC"
        from zoneinfo import ZoneInfo

        n = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tzname))
        return n.weekday() in days and start <= n.hour < end
    except Exception:
        return True


async def _execute_plan(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    workflow: dict,
    plan: WalkPlan,
    event: str,
    data: dict,
    custom_values: dict | None,
) -> dict:
    from src.services.automation_actions import execute_action

    executed = skipped = 0
    for idx, node in enumerate(plan.actions):
        try:
            status = await execute_action(
                db,
                tenant=tenant,
                contact=contact,
                action=node,
                event=event,
                data=data,
                rule_key=workflow.get("id"),
                custom_values=custom_values,
            )
            if isinstance(status, str) and status.startswith("deferred:"):
                deferred_node = None
                if idx < len(plan.action_keys) and plan.action_keys[idx]:
                    deferred_node = plan.action_keys[idx]
                elif node.get("id"):
                    deferred_node = node.get("id")
                return {
                    "executed": executed,
                    "skipped": skipped,
                    "waited": False,
                    "error": plan.error,
                    "deferred": status,
                    "deferred_node": deferred_node,
                }
            if status == "skipped":
                skipped += 1
            else:
                executed += 1
        except Exception as exc:
            logger.warning(
                "workflow_engine.node_failed wf=%s node=%s %s",
                workflow.get("id"),
                node.get("id"),
                str(exc)[:200],
            )
            skipped += 1
    waited = False
    if plan.wait_node is not None and plan.resume_node:
        await _persist_wait(
            db,
            tenant=tenant,
            contact=contact,
            workflow=workflow,
            wait_node=plan.wait_node,
            resume_node=plan.resume_node,
            event=event,
            data=data,
        )
        waited = True
    return {"executed": executed, "skipped": skipped, "waited": waited, "error": plan.error}


async def _write_resume_row(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    workflow: dict,
    resume_node: str,
    event: str,
    data: dict,
    run_at: datetime,
    dedupe_key: str | None = None,
) -> None:
    stored = {
        "type": RESUME_MARKER,
        "workflow_id": workflow.get("id"),
        "resume_node": resume_node,
        "_event": event,
        "_data": data or {},
    }
    existing: ScheduledAction | None = None
    if dedupe_key:
        existing = (
            await db.execute(
                select(ScheduledAction).where(
                    ScheduledAction.org_id == tenant.org_id,
                    ScheduledAction.dedupe_key == dedupe_key,
                    ScheduledAction.status == "pending",
                )
            )
        ).scalar_one_or_none()
    if existing is not None:
        existing.run_at = run_at
        existing.action = stored
        existing.contact_id = contact.id if contact else existing.contact_id
        existing.rule_key = workflow.get("id")
    else:
        db.add(
            ScheduledAction(
                org_id=tenant.org_id,
                contact_id=contact.id if contact else None,
                run_at=run_at,
                action=stored,
                dedupe_key=dedupe_key,
                rule_key=workflow.get("id"),
            )
        )
    await db.flush()


async def _persist_wait(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    workflow: dict,
    wait_node: dict,
    resume_node: str,
    event: str,
    data: dict,
) -> None:
    from src.services.automation_actions import _resolve_run_at, render_template

    try:
        run_at = _resolve_run_at(wait_node, contact, data)
    except (ValueError, TypeError) as exc:
        logger.warning("workflow_engine.wait.bad_run_at %s", str(exc)[:200])
        return
    dedupe_key = wait_node.get("dedupe_key")
    if dedupe_key:
        dedupe_key = render_template(str(dedupe_key), contact, data, raw=True).strip() or None
    await _write_resume_row(
        db,
        tenant=tenant,
        contact=contact,
        workflow=workflow,
        resume_node=resume_node,
        event=event,
        data=data,
        run_at=run_at,
        dedupe_key=dedupe_key,
    )


def _trigger_conditions_match(workflow: dict, contact: Contact | None, data: dict) -> bool:
    from src.services.automation_actions import gate_lookup

    conds = workflow.get("trigger_conditions") or {}
    if not isinstance(conds, dict):
        return False
    for key, expected in conds.items():
        actual = gate_lookup(key, contact, data)
        if _as_str(actual) != _as_str(expected):
            return False
    return True


async def run_workflows_for_event(
    db: AsyncSession, *, tenant: Tenant, event: str, data: dict
) -> dict:
    workflows = ((tenant.agent_config or {}).get("automations") or {}).get("workflows") or []
    if not workflows:
        return {"workflows": 0, "executed": 0, "skipped": 0, "waited": 0}
    from src.services.automation_actions import fetch_event_contact

    contact = await fetch_event_contact(db, tenant, data)
    from src.services.custom_values import resolve_custom_values

    custom_values = await resolve_custom_values(db, tenant.org_id)
    ctx = await _build_context(db, tenant=tenant, contact=contact, data=data)
    totals = {"workflows": 0, "executed": 0, "skipped": 0, "waited": 0}
    for wf in workflows:
        if not isinstance(wf, dict) or wf.get("enabled") is False:
            continue
        if (wf.get("trigger") or wf.get("event")) != event:
            continue
        if not _trigger_conditions_match(wf, contact, data):
            continue
        plan = plan_execution(wf, ctx)
        ran = await _execute_plan(
            db,
            tenant=tenant,
            contact=contact,
            workflow=wf,
            plan=plan,
            event=event,
            data=data,
            custom_values=custom_values,
        )
        totals["workflows"] += 1
        totals["executed"] += ran["executed"]
        totals["skipped"] += ran["skipped"]
        totals["waited"] += 1 if ran["waited"] else 0
        deferred_node = ran.get("deferred_node")
        if ran.get("deferred") and deferred_node:
            await _write_resume_row(
                db,
                tenant=tenant,
                contact=contact,
                workflow=wf,
                resume_node=str(deferred_node),
                event=event,
                data=data,
                run_at=datetime.now(timezone.utc) + timedelta(hours=DEFERRED_ACTION_RETRY_HOURS),
            )
    return totals


async def resume_workflow(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    workflow_id: str,
    resume_node: str,
    event: str,
    data: dict,
) -> dict:
    workflows = ((tenant.agent_config or {}).get("automations") or {}).get("workflows") or []
    wf = next((w for w in workflows if isinstance(w, dict) and w.get("id") == workflow_id), None)
    if wf is None:
        logger.warning("workflow_engine.resume.missing_wf id=%s org=%s", workflow_id, tenant.org_id)
        return {"resumed": False, "reason": "workflow gone"}
    if resume_node not in (wf.get("nodes") or {}):
        logger.warning(
            "workflow_engine.resume.missing_node wf=%s node=%s", workflow_id, resume_node
        )
        return {"resumed": False, "reason": "resume node gone"}
    from src.services.custom_values import resolve_custom_values

    custom_values = await resolve_custom_values(db, tenant.org_id)
    ctx = await _build_context(db, tenant=tenant, contact=contact, data=data)
    plan = plan_execution(wf, ctx, start_node=resume_node)
    ran = await _execute_plan(
        db,
        tenant=tenant,
        contact=contact,
        workflow=wf,
        plan=plan,
        event=event,
        data=data,
        custom_values=custom_values,
    )
    ran["resumed"] = True
    return ran


def validate_workflow(wf: object, *, action_validator: Callable[[dict], Any]) -> dict:
    from src.services.automation_actions import present_timing_keys

    if not isinstance(wf, dict):
        raise ValueError("workflow must be an object")
    wid = wf.get("id")
    if not isinstance(wid, str) or not wid.strip():
        raise ValueError("workflow requires a non-empty string 'id'")
    trigger = wf.get("trigger") or wf.get("event")
    if not isinstance(trigger, str) or not trigger.strip():
        raise ValueError(f"workflow '{wid}' requires a non-empty 'trigger'")
    nodes = wf.get("nodes")
    if not isinstance(nodes, dict) or not nodes:
        raise ValueError(f"workflow '{wid}' requires a non-empty 'nodes' object")
    entry = wf.get("entry")
    if entry not in nodes:
        raise ValueError(f"workflow '{wid}' entry '{entry}' not in nodes")

    def edge_ok(target: object) -> bool:
        return target is None or (isinstance(target, str) and (target == "" or target in nodes))

    for nid, node in nodes.items():
        if not isinstance(node, dict):
            raise ValueError(f"workflow '{wid}' node '{nid}' must be an object")
        ntype = node.get("type")
        if ntype == "goto":
            if node.get("target") not in nodes:
                raise ValueError(f"node '{nid}' goto target missing")
        elif ntype == "if_else":
            segs = node.get("segments")
            if not isinstance(segs, list) or not segs:
                raise ValueError(f"node '{nid}' if_else needs a non-empty 'segments' list")
            for seg in segs:
                if not isinstance(seg, dict):
                    raise ValueError(f"node '{nid}' segment must be an object")
                if not edge_ok(seg.get("next")):
                    raise ValueError(f"node '{nid}' segment next '{seg.get('next')}' invalid")
                for cond in seg.get("conditions") or []:
                    if not isinstance(cond, dict) or _as_str(cond.get("op")) not in _OPS + (
                        "is",
                        "is_not",
                        "exists",
                        "not_exists",
                    ):
                        raise ValueError(
                            f"node '{nid}' bad condition op '{(cond or {}).get('op')}'"
                        )
            if not edge_ok(node.get("default_next")):
                raise ValueError(f"node '{nid}' default_next invalid")
        elif ntype == "wait":
            timing = present_timing_keys(node)
            if len(timing) != 1:
                raise ValueError(
                    f"node '{nid}' wait needs exactly one of delay_minutes|at|before_start_minutes"
                )
            if not edge_ok(node.get("next")):
                raise ValueError(f"node '{nid}' wait next invalid")
        else:
            action_validator(node)
            if not edge_ok(node.get("next")):
                raise ValueError(f"node '{nid}' next '{node.get('next')}' invalid")
    return wf
