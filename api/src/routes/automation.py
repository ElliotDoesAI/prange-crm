from __future__ import annotations
from hmac import compare_digest
import logging
import uuid
import secrets
from sqlalchemy import update
from fastapi import Response
from src.core.models.crm import Tenant
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from datetime import datetime
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.routes._http import bind_scope, http_errors
from src.services.automation_actions import (
    ACTION_TYPES,
    SCHEDULABLE_ACTION_TYPES,
    present_timing_keys,
)
from src.services.workflow_engine import (
    CONDITION_FIELDS as WORKFLOW_CONDITION_FIELDS,
    CONDITION_OPS as WORKFLOW_CONDITION_OPS,
)
from src.services.work_control import automation as automation_app
from src.services.work_control import automation_hooks as automation_hooks_app

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/automation", tags=["automation"])
ACTOR = "agent:automation"


def _check_secret(provided: str | None) -> None:
    expected = settings.bridge_crm_shared_secret or ""
    if not expected or not compare_digest((provided or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="bad shared secret")


class TagBody(BaseModel):
    location_id: str
    contact_id: uuid.UUID
    tag: str


@router.post("/add-tag")
async def add_tag(
    body: TagBody,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await automation_hooks_app(db).add_tag(
            location_id=body.location_id, contact_id=body.contact_id, tag=body.tag
        )


class SmsBody(BaseModel):
    location_id: str
    contact_id: uuid.UUID
    body: str


@router.post("/send-sms")
async def automation_send_sms(
    payload: SmsBody,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    _check_secret(x_crm_secret)
    with http_errors():
        return await automation_hooks_app(db).send_sms(
            location_id=payload.location_id, contact_id=payload.contact_id, body=payload.body
        )


rules_router = APIRouter(prefix="/automations", tags=["automations"])


@rules_router.post("/webhook-signing-key")
async def generate_webhook_key(response: Response, org: OrgContext = Depends(get_current_org),
                               db: AsyncSession = Depends(get_db)) -> dict:
    if org.impersonating or not org.member or org.member.role not in ADMIN_MEMBER_ROLES:
        raise HTTPException(403, "Workspace administrator required")
    key = secrets.token_urlsafe(32)
    result = await db.execute(update(Tenant).where(Tenant.org_id == org.org.id)
                              .values(webhook_signing_secret=key).returning(Tenant.id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(404, "Workspace configuration not found")
    response.headers["Cache-Control"] = "no-store"
    return {"key": key}


KNOWN_TRIGGERS = (
    "lead_created",
    "appointment_booked",
    "appointment_rescheduled",
    "appointment_canceled",
    "appointment_no_show",
    "appointment_showed",
    "message_received",
    "stage_changed",
    "opportunity_won",
    "quote_approved",
    "no_reply",
    "onboarding_submitted",
    "form_submitted",
    "trigger_link_clicked",
)
_MAX_RULES = 50
_MAX_ACTIONS_PER_RULE = 10


def _validate_action(action: object, *, nested: bool = False) -> dict:
    """Validate one action node against the known vocabulary."""

    def bad(msg: str) -> HTTPException:
        return HTTPException(status_code=422, detail=f"invalid action: {msg}")

    if not isinstance(action, dict):
        raise bad("each action must be an object")
    kind = action.get("type")
    allowed = SCHEDULABLE_ACTION_TYPES if nested else ACTION_TYPES
    if kind not in allowed:
        raise bad(f"unknown type '{kind}' - allowed: {', '.join(allowed)}")

    def need_str(field: str) -> str:
        value = action.get(field)
        if not isinstance(value, str) or not value.strip():
            raise bad(f"'{kind}' requires non-empty string '{field}'")
        return value

    if kind == "add_tag":
        need_str("tag")
    elif kind == "send_sms":
        need_str("body")
    elif kind == "webhook":
        url = need_str("url")
        if not url.startswith(("http://", "https://")):
            raise bad("'webhook' url must be http(s)")
    elif kind == "http_request":
        url = need_str("url")
        if not url.startswith(("http://", "https://")):
            raise bad("'http_request' url must be http(s)")
        method = (action.get("method") or "GET").upper()
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise bad(f"'http_request' method '{method}' not allowed")
        headers = action.get("headers")
        if headers is not None and (not isinstance(headers, dict)):
            raise bad("'http_request' headers must be an object")
    elif kind == "send_email":
        need_str("subject_template")
        need_str("body_template")
    elif kind == "move_stage":
        need_str("stage_name")
    elif kind == "update_contact_field":
        need_str("field")
        if "value" not in action:
            raise bad("'update_contact_field' requires a 'value'")
    elif kind == "notify":
        need_str("body_template")
    elif kind == "request_review":
        ch = action.get("channel")
        if ch is not None and ch not in ("sms", "email"):
            raise bad("'request_review' channel must be 'sms' or 'email'")
        tmpl = action.get("template")
        if tmpl is not None and (not isinstance(tmpl, str)):
            raise bad("'request_review' template must be a string")
    elif kind == "schedule":
        timing = present_timing_keys(action)
        if len(timing) != 1:
            raise bad("'schedule' needs exactly one of delay_minutes | at | before_start_minutes")
        for k in ("delay_minutes", "before_start_minutes"):
            if action.get(k) is not None and (not isinstance(action[k], (int, float))):
                raise bad(f"'schedule' {k} must be a number")
        _validate_action(action.get("action"), nested=True)
    elif kind == "cancel_scheduled":
        need_str("dedupe_key")
    return action


def _validate_rules(rules: object) -> list[dict]:
    if not isinstance(rules, list):
        raise HTTPException(status_code=422, detail="rules must be a list")
    if len(rules) > _MAX_RULES:
        raise HTTPException(status_code=422, detail=f"max {_MAX_RULES} rules")
    seen_keys: set[str] = set()
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise HTTPException(status_code=422, detail=f"rule[{i}] must be an object")
        key = rule.get("key")
        if not isinstance(key, str) or not key.strip():
            raise HTTPException(
                status_code=422, detail=f"rule[{i}] requires a non-empty string 'key'"
            )
        if key in seen_keys:
            raise HTTPException(status_code=422, detail=f"duplicate rule key '{key}'")
        seen_keys.add(key)
        trigger = rule.get("trigger") or rule.get("event")
        if not isinstance(trigger, str) or not trigger.strip():
            raise HTTPException(
                status_code=422, detail=f"rule '{key}' requires a non-empty string 'trigger'"
            )
        conditions = rule.get("conditions")
        if conditions is not None and (not isinstance(conditions, dict)):
            raise HTTPException(
                status_code=422, detail=f"rule '{key}' conditions must be an object"
            )
        enabled = rule.get("enabled")
        if enabled is not None and (not isinstance(enabled, bool)):
            raise HTTPException(status_code=422, detail=f"rule '{key}' enabled must be a boolean")
        actions = rule.get("actions")
        if not isinstance(actions, list) or not actions:
            raise HTTPException(
                status_code=422, detail=f"rule '{key}' requires a non-empty 'actions' list"
            )
        if len(actions) > _MAX_ACTIONS_PER_RULE:
            raise HTTPException(
                status_code=422, detail=f"rule '{key}': max {_MAX_ACTIONS_PER_RULE} actions"
            )
        for action in actions:
            try:
                _validate_action(action)
            except HTTPException as exc:
                raise HTTPException(status_code=422, detail=f"rule '{key}': {exc.detail}")
    return rules


class RulesOut(BaseModel):
    rules: list[dict]
    triggers: list[str]
    action_types: list[str]


class RulesIn(BaseModel):
    rules: list[dict]


@rules_router.get("/rules", response_model=RulesOut)
async def get_rules(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> RulesOut:
    with http_errors():
        rules = await automation_app(bind_scope(db, org)).get_rules_blob()
    return RulesOut(rules=rules, triggers=list(KNOWN_TRIGGERS), action_types=list(ACTION_TYPES))


@rules_router.put("/rules", response_model=RulesOut)
async def put_rules(
    body: RulesIn, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> RulesOut:
    rules = _validate_rules(body.rules)
    with http_errors():
        rules = await automation_app(bind_scope(db, org)).put_rules_blob(rules)
    return RulesOut(rules=rules, triggers=list(KNOWN_TRIGGERS), action_types=list(ACTION_TYPES))


_MAX_WORKFLOWS = 50
_MAX_NODES_PER_WORKFLOW = 200
WORKFLOW_NODE_TYPES = ("if_else", "goto", "wait", *ACTION_TYPES)


def _validate_workflows(workflows: object) -> list[dict]:
    from src.services.workflow_engine import validate_workflow

    if not isinstance(workflows, list):
        raise HTTPException(status_code=422, detail="workflows must be a list")
    if len(workflows) > _MAX_WORKFLOWS:
        raise HTTPException(status_code=422, detail=f"max {_MAX_WORKFLOWS} workflows")
    seen: set[str] = set()
    for i, wf in enumerate(workflows):
        if not isinstance(wf, dict):
            raise HTTPException(status_code=422, detail=f"workflow[{i}] must be an object")
        nodes = wf.get("nodes")
        if isinstance(nodes, dict) and len(nodes) > _MAX_NODES_PER_WORKFLOW:
            raise HTTPException(
                status_code=422, detail=f"workflow[{i}]: max {_MAX_NODES_PER_WORKFLOW} nodes"
            )
        try:
            validate_workflow(wf, action_validator=lambda n: _validate_action(n))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"workflow[{i}]: {exc}")
        wid = wf.get("id")
        if wid in seen:
            raise HTTPException(status_code=422, detail=f"duplicate workflow id '{wid}'")
        seen.add(wid)
    return workflows


class WorkflowsOut(BaseModel):
    workflows: list[dict]
    triggers: list[str]
    node_types: list[str]
    condition_fields: list[str]
    condition_ops: list[str]


class WorkflowsIn(BaseModel):
    workflows: list[dict]


@rules_router.get("/workflows", response_model=WorkflowsOut)
async def get_workflows(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> WorkflowsOut:
    with http_errors():
        workflows = await automation_app(bind_scope(db, org)).get_workflows_blob()
    return WorkflowsOut(
        workflows=workflows,
        triggers=list(KNOWN_TRIGGERS),
        node_types=list(WORKFLOW_NODE_TYPES),
        condition_fields=list(WORKFLOW_CONDITION_FIELDS),
        condition_ops=list(WORKFLOW_CONDITION_OPS),
    )


@rules_router.put("/workflows", response_model=WorkflowsOut)
async def put_workflows(
    body: WorkflowsIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> WorkflowsOut:
    workflows = _validate_workflows(body.workflows)
    with http_errors():
        workflows = await automation_app(bind_scope(db, org)).put_workflows_blob(workflows)
    return WorkflowsOut(
        workflows=workflows,
        triggers=list(KNOWN_TRIGGERS),
        node_types=list(WORKFLOW_NODE_TYPES),
        condition_fields=list(WORKFLOW_CONDITION_FIELDS),
        condition_ops=list(WORKFLOW_CONDITION_OPS),
    )


class ScheduledOut(BaseModel):
    id: uuid.UUID
    run_at: datetime
    status: str
    action_type: str | None
    dedupe_key: str | None
    rule_key: str | None
    attempts: int
    last_error: str | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    created_at: datetime


class ScheduledList(BaseModel):
    items: list[ScheduledOut]


@rules_router.get("/scheduled", response_model=ScheduledList)
async def list_scheduled(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    status: str = Query(default="pending"),
    limit: int = Query(default=100, le=500),
) -> ScheduledList:
    with http_errors():
        rows = await automation_app(bind_scope(db, org)).list_scheduled(status=status, limit=limit)
    return ScheduledList(items=[ScheduledOut(**row) for row in rows])


from src.core.permissions import enforce_module

enforce_module(rules_router, "automations")
