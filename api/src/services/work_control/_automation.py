from __future__ import annotations
import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from src.core.models.automation import SCHEDULED_STATUSES, ScheduledAction
from src.core.models.crm import Contact, Conversation, Tag, Tenant
from src.core.scope import Scope
from src.integrations.telephony import send_sms
from src.services._errors import BadGateway, BadRequest, Forbidden, InvalidInput, NotFound
from src.services.timeline import record

logger = logging.getLogger(__name__)
ACTOR = "agent:automation"


class AutomationHooks:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def resolve(self, location_id: str, contact_id: uuid.UUID) -> tuple[Tenant, Contact]:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.location_id == location_id))
        ).scalar_one_or_none()
        if not tenant:
            raise NotFound("unknown location_id")
        contact = (
            await self.db.execute(
                select(Contact).where(Contact.id == contact_id, Contact.org_id == tenant.org_id)
            )
        ).scalar_one_or_none()
        if not contact:
            raise NotFound("contact not found")
        return (tenant, contact)

    async def add_tag(self, *, location_id: str, contact_id: uuid.UUID, tag: str) -> dict[str, Any]:
        tenant, contact = await self.resolve(location_id, contact_id)
        name = tag.strip()
        if not name:
            raise BadRequest("tag required")
        tags = list(contact.tags or [])
        if name not in tags:
            tags.append(name)
            contact.tags = tags
            flag_modified(contact, "tags")
            existing = (
                await self.db.execute(
                    select(Tag).where(Tag.org_id == tenant.org_id, Tag.name == name)
                )
            ).scalar_one_or_none()
            if existing is None:
                self.db.add(Tag(org_id=tenant.org_id, name=name))
            await record(
                self.db,
                org_id=tenant.org_id,
                contact_id=contact.id,
                kind="tag_added",
                body=f"Tag '{name}' added by automation",
                actor=ACTOR,
                meta={"tag": name},
            )
            await self.db.flush()
            added = True
        else:
            added = False
        return {"ok": True, "added": added, "tags": contact.tags}

    async def send_sms(
        self, *, location_id: str, contact_id: uuid.UUID, body: str
    ) -> dict[str, Any]:
        tenant, contact = await self.resolve(location_id, contact_id)
        text = (body or "").strip()
        if not text:
            raise BadRequest("body required")
        if not contact.phone:
            raise BadRequest("contact has no phone")
        if contact.dnc:
            raise Forbidden("contact is on the DNC list")
        conv = (
            await self.db.execute(
                select(Conversation).where(
                    Conversation.org_id == tenant.org_id,
                    Conversation.contact_id == contact.id,
                    Conversation.channel == "sms",
                )
            )
        ).scalar_one_or_none()
        if conv is None:
            conv = Conversation(org_id=tenant.org_id, contact_id=contact.id, channel="sms")
            self.db.add(conv)
            await self.db.flush()
        sms_from = tenant.sms_number or tenant.primary_number
        result = await send_sms(
            db=self.db,
            location_id=tenant.location_id,
            to=contact.phone,
            body=text,
            from_number=sms_from,
        )
        if not result.get("provider_message_id"):
            raise BadGateway("SMS acceptance was not confirmed.")
        act = await record(
            self.db,
            org_id=tenant.org_id,
            contact_id=contact.id,
            kind="sms",
            direction="outbound",
            body=text,
            actor=ACTOR,
            conversation_id=conv.id,
            provider_message_id=result.get("provider_message_id"),
            meta={
                "status": result.get("status", "queued"),
                "from_number": sms_from,
                "to_number": contact.phone,
            },
        )
        conv.last_message_at = datetime.now(timezone.utc)
        conv.last_message_preview = text[:280]
        await self.db.flush()
        return {"ok": True, "status": result.get("status"), "activity_id": str(act.id)}


class AutomationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def tenant(self) -> Tenant:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == self.scope.organization_id))
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFound("no tenant for this org")
        return tenant

    async def get_rules_blob(self) -> list:
        tenant = await self.tenant()
        return ((tenant.agent_config or {}).get("automations") or {}).get("rules") or []

    async def put_rules_blob(self, rules: list) -> list:
        tenant = await self.tenant()
        config = dict(tenant.agent_config or {})
        automations = dict(config.get("automations") or {})
        automations["rules"] = rules
        config["automations"] = automations
        tenant.agent_config = config
        flag_modified(tenant, "agent_config")
        await self.db.flush()
        logger.info(
            "automations.rules.updated org=%s count=%s", self.scope.organization_id, len(rules)
        )
        return rules

    async def get_workflows_blob(self) -> list:
        tenant = await self.tenant()
        return ((tenant.agent_config or {}).get("automations") or {}).get("workflows") or []

    async def put_workflows_blob(self, workflows: list) -> list:
        tenant = await self.tenant()
        config = dict(tenant.agent_config or {})
        automations = dict(config.get("automations") or {})
        automations["workflows"] = workflows
        config["automations"] = automations
        tenant.agent_config = config
        flag_modified(tenant, "agent_config")
        await self.db.flush()
        logger.info(
            "automations.workflows.updated org=%s count=%s",
            self.scope.organization_id,
            len(workflows),
        )
        return workflows

    async def list_scheduled(self, *, status: str, limit: int) -> list[dict[str, Any]]:
        query = (
            select(ScheduledAction, Contact)
            .outerjoin(Contact, Contact.id == ScheduledAction.contact_id)
            .where(ScheduledAction.org_id == self.scope.organization_id)
        )
        if status != "all":
            if status not in SCHEDULED_STATUSES:
                raise InvalidInput(f"status must be one of {SCHEDULED_STATUSES} or 'all'")
            query = query.where(ScheduledAction.status == status)
        rows = (await self.db.execute(query.order_by(ScheduledAction.run_at).limit(limit))).all()
        items = []
        for sched, contact in rows:
            action = sched.action or {}
            items.append(
                {
                    "id": sched.id,
                    "run_at": sched.run_at,
                    "status": sched.status,
                    "action_type": action.get("type"),
                    "dedupe_key": sched.dedupe_key,
                    "rule_key": sched.rule_key,
                    "attempts": sched.attempts,
                    "last_error": sched.last_error,
                    "contact_id": sched.contact_id,
                    "contact_name": contact.full_name if contact else None,
                    "created_at": sched.created_at,
                }
            )
        return items
