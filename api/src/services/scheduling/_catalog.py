from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.attributes import flag_modified
from src.core.config import settings
from src.core.models.crm import Tenant
from src.core.models.scheduling import (
    CALENDAR_TYPES,
    AvailabilitySchedule,
    Calendar,
    CalendarMember,
    CalendarResource,
    EventType,
    EventTypeResource,
)
from src.core.oauth_state import sign
from src.core.scope import Scope
from src.integrations import google_mail
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.booking_messages import (
    get_booking_messages,
    normalize_messages,
    regenerate_appointment_rules,
)
from src.services.email_accounts import canonical_org_account
from src.services.scheduling._lookups import (
    require_calendar,
    require_event_type,
    require_resource,
    require_slug,
    slugify,
)


class CatalogWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def booking_messages(self) -> dict:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == self.scope.organization_id))
        ).scalar_one_or_none()
        return get_booking_messages(tenant)

    async def save_booking_messages(self, raw: dict) -> dict:
        tenant = (
            await self.db.execute(select(Tenant).where(Tenant.org_id == self.scope.organization_id))
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFound("no tenant for this org")
        messages = normalize_messages(raw)
        config = dict(tenant.agent_config or {})
        config["booking_messages"] = messages
        managed_rules = regenerate_appointment_rules(config, messages)
        tenant.agent_config = config
        flag_modified(tenant, "agent_config")
        await self.db.flush()
        return {**messages, "managed_rules": managed_rules}

    async def list_calendars(self) -> list[Calendar]:
        return list(
            (
                await self.db.execute(
                    select(Calendar)
                    .where(Calendar.org_id == self.scope.organization_id)
                    .order_by(Calendar.created_at)
                )
            )
            .scalars()
            .all()
        )

    async def create_calendar(
        self,
        *,
        name: str,
        description: str | None,
        slug: str | None,
        calendar_type: str,
        rr_strategy: str,
        auto_confirm: bool,
        widget_config: dict | None,
        confirmation_config: dict | None,
    ) -> Calendar:
        if calendar_type not in CALENDAR_TYPES:
            raise InvalidInput(f"calendar_type must be one of {CALENDAR_TYPES}")
        slug_value = require_slug(slug or slugify(name))
        calendar = Calendar(
            org_id=self.scope.organization_id,
            name=name,
            description=description,
            slug=slug_value,
            calendar_type=calendar_type,
            rr_strategy=rr_strategy,
            auto_confirm=auto_confirm,
            widget_config=widget_config,
            confirmation_config=confirmation_config,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(calendar)
                await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("slug already in use") from exc
        org_tz = (
            (self.scope.organization.settings or {}).get("timezone") or "UTC"
            if isinstance(self.scope.organization.settings, dict)
            else "UTC"
        )
        event_slug = slug_value
        taken = (
            await self.db.execute(
                select(EventType.id).where(
                    EventType.org_id == self.scope.organization_id, EventType.slug == event_slug
                )
            )
        ).first()
        if taken:
            event_slug = f"{slug_value}-meeting"
        self.db.add(
            EventType(
                org_id=self.scope.organization_id,
                calendar_id=calendar.id,
                name=name,
                slug=event_slug,
                description=None,
                duration_min=30,
                slot_interval_min=30,
            )
        )
        self.db.add(
            CalendarMember(
                org_id=self.scope.organization_id,
                calendar_id=calendar.id,
                member_user_id=self.scope.user_id,
                priority=0.5,
                is_primary=True,
                timezone=org_tz,
            )
        )
        self.db.add(
            AvailabilitySchedule(
                org_id=self.scope.organization_id,
                calendar_id=calendar.id,
                member_user_id=None,
                timezone=org_tz,
                weekly=[
                    {"weekday": day, "open_minute": 540, "close_minute": 1020} for day in range(5)
                ],
                overrides=[],
            )
        )
        try:
            async with self.db.begin_nested():
                await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("event-type slug already in use") from exc
        await self.db.refresh(calendar)
        return calendar

    async def update_calendar(self, calendar_id: uuid.UUID, changes: dict[str, Any]) -> Calendar:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        if "calendar_type" in changes and changes["calendar_type"] not in CALENDAR_TYPES:
            raise InvalidInput("invalid calendar_type")
        for key, value in changes.items():
            setattr(calendar, key, value)
        await self.db.flush()
        await self.db.refresh(calendar)
        return calendar

    async def delete_calendar(self, calendar_id: uuid.UUID) -> None:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        await self.db.delete(calendar)
        await self.db.flush()

    async def list_members(self, calendar_id: uuid.UUID) -> list[CalendarMember]:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        return list(
            (
                await self.db.execute(
                    select(CalendarMember).where(
                        CalendarMember.calendar_id == calendar_id,
                        CalendarMember.org_id == self.scope.organization_id,
                    )
                )
            )
            .scalars()
            .all()
        )

    async def set_members(self, calendar_id: uuid.UUID, members: list[dict]) -> int:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        existing = (
            (
                await self.db.execute(
                    select(CalendarMember).where(
                        CalendarMember.calendar_id == calendar_id,
                        CalendarMember.org_id == self.scope.organization_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for member in existing:
            await self.db.delete(member)
        await self.db.flush()
        for member in members:
            if member["priority"] not in (0, 0.5, 1):
                raise InvalidInput("priority must be 0, 0.5, or 1")
            self.db.add(
                CalendarMember(
                    org_id=self.scope.organization_id,
                    calendar_id=calendar.id,
                    member_user_id=member["member_user_id"],
                    priority=member["priority"],
                    is_primary=member["is_primary"],
                    timezone=member["timezone"],
                )
            )
        await self.db.flush()
        return len(members)

    def connect_url(self) -> str | None:
        if (settings.google_calendar_oauth_client_id or "").strip():
            from src.services.scheduling._connect import redirect_uri, sign_state

            state = sign_state(self.scope.organization_id, self.scope.user_id)
            return google_mail.oauth_authorize_url_calendar(state, redirect_uri())
        if not settings.google_oauth_client_id:
            return None
        base = (settings.public_base_url or "").rstrip("/")
        redirect_uri = f"{base}/api/v1/email/oauth/callback"
        state = sign("gmail_mailbox", self.scope.organization_id, self.scope.user_id)
        return google_mail.oauth_authorize_url_mailbox(state, redirect_uri)

    async def sync_status(self, calendar_id: uuid.UUID) -> dict:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        account = await canonical_org_account(self.db, self.scope.organization_id)
        connected = account is not None
        scope_ok = (
            google_mail.calendar_freebusy_scope_granted(account.scopes)
            if account is not None
            else False
        )
        members = (
            (
                await self.db.execute(
                    select(CalendarMember).where(
                        CalendarMember.calendar_id == calendar_id,
                        CalendarMember.org_id == self.scope.organization_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        from src.services import calendar_connections as cc
        from src.services import calendar_sync_health as sync_health

        org_settings = self.scope.organization.settings or {}
        return {
            "connected": connected,
            "account_email": account.email if account else None,
            "freebusy_scope_granted": scope_ok,
            "reconsent_required": connected and (not scope_ok),
            "connect_url": self.connect_url(),
            "sync_warnings": {
                str(member.member_user_id): sync_health.member_warnings(
                    org_settings, member.member_user_id
                )
                for member in members
                if sync_health.member_warnings(org_settings, member.member_user_id)
            },
            "members": [
                {
                    "member_user_id": str(member.member_user_id),
                    "sync_enabled": cc.member_is_connected(org_settings, member.member_user_id)
                    or bool((member.sync_config or {}).get("enabled")),
                    "connected_email": cc.member_connected_email(
                        org_settings, member.member_user_id
                    ),
                    "google_calendar_id": cc.member_write_calendar_id(
                        org_settings, member.member_user_id
                    )
                    or (member.sync_config or {}).get("google_calendar_id")
                    or "primary",
                    "sync_warnings": sync_health.member_warnings(
                        org_settings, member.member_user_id
                    ),
                }
                for member in members
            ],
        }

    async def set_member_sync(
        self,
        calendar_id: uuid.UUID,
        member_user_id: uuid.UUID,
        *,
        enabled: bool,
        google_calendar_id: str,
    ) -> dict:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        member = (
            await self.db.execute(
                select(CalendarMember).where(
                    CalendarMember.calendar_id == calendar_id,
                    CalendarMember.member_user_id == member_user_id,
                    CalendarMember.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise NotFound("calendar member not found")
        member.sync_config = {
            "provider": "google",
            "enabled": enabled,
            "google_calendar_id": (google_calendar_id or "primary").strip() or "primary",
        }
        await self.db.flush()
        account = await canonical_org_account(self.db, self.scope.organization_id)
        scope_ok = (
            google_mail.calendar_freebusy_scope_granted(account.scopes)
            if account is not None
            else False
        )
        return {
            "member_user_id": str(member_user_id),
            "sync_enabled": enabled,
            "google_calendar_id": member.sync_config["google_calendar_id"],
            "freebusy_scope_granted": scope_ok,
            "reconsent_required": enabled and (not scope_ok),
        }

    async def list_event_types(self, calendar_id: uuid.UUID) -> list[EventType]:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        return list(
            (
                await self.db.execute(
                    select(EventType)
                    .where(
                        EventType.calendar_id == calendar_id,
                        EventType.org_id == self.scope.organization_id,
                    )
                    .order_by(EventType.created_at)
                )
            )
            .scalars()
            .all()
        )

    async def create_event_type(self, calendar_id: uuid.UUID, fields: dict[str, Any]) -> EventType:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        slug_value = require_slug(fields.pop("slug") or slugify(fields["name"]))
        event_type = EventType(
            org_id=self.scope.organization_id, calendar_id=calendar.id, slug=slug_value, **fields
        )
        try:
            async with self.db.begin_nested():
                self.db.add(event_type)
                await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("event-type slug already in use") from exc
        return event_type

    async def update_event_type(
        self, event_type_id: uuid.UUID, changes: dict[str, Any]
    ) -> EventType:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        if "slug" in changes and changes["slug"] is not None:
            changes["slug"] = require_slug(changes["slug"].strip())
        for key, value in changes.items():
            setattr(event_type, key, value)
        try:
            async with self.db.begin_nested():
                await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("event-type slug already in use") from exc
        return event_type

    async def delete_event_type(self, event_type_id: uuid.UUID) -> None:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        await self.db.delete(event_type)
        await self.db.flush()

    async def list_resources(self, calendar_id: uuid.UUID) -> list[CalendarResource]:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        return list(
            (
                await self.db.execute(
                    select(CalendarResource)
                    .where(
                        CalendarResource.calendar_id == calendar_id,
                        CalendarResource.org_id == self.scope.organization_id,
                    )
                    .order_by(CalendarResource.created_at)
                )
            )
            .scalars()
            .all()
        )

    async def create_resource(
        self, calendar_id: uuid.UUID, fields: dict[str, Any]
    ) -> CalendarResource:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        key = (fields.pop("key") or slugify(fields["name"])).lower()
        resource = CalendarResource(
            org_id=self.scope.organization_id, calendar_id=calendar.id, key=key, **fields
        )
        try:
            async with self.db.begin_nested():
                self.db.add(resource)
                await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("resource key already in use") from exc
        return resource

    async def update_resource(
        self, calendar_id: uuid.UUID, resource_id: uuid.UUID, changes: dict[str, Any]
    ) -> CalendarResource:
        resource = await require_resource(
            self.db, self.scope.organization_id, calendar_id, resource_id
        )
        for key, value in changes.items():
            setattr(resource, key, value)
        await self.db.flush()
        return resource

    async def delete_resource(self, calendar_id: uuid.UUID, resource_id: uuid.UUID) -> None:
        resource = await require_resource(
            self.db, self.scope.organization_id, calendar_id, resource_id
        )
        await self.db.delete(resource)
        await self.db.flush()

    async def list_event_type_resources(self, event_type_id: uuid.UUID) -> list[EventTypeResource]:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        return list(
            (
                await self.db.execute(
                    select(EventTypeResource).where(
                        EventTypeResource.event_type_id == event_type.id
                    )
                )
            )
            .scalars()
            .all()
        )

    async def set_event_type_resources(self, event_type_id: uuid.UUID, links: list[dict]) -> int:
        event_type = await require_event_type(self.db, self.scope.organization_id, event_type_id)
        for link in links:
            resource = (
                await self.db.execute(
                    select(CalendarResource).where(
                        CalendarResource.id == link["calendar_resource_id"],
                        CalendarResource.org_id == self.scope.organization_id,
                        CalendarResource.calendar_id == event_type.calendar_id,
                    )
                )
            ).scalar_one_or_none()
            if resource is None:
                raise NotFound(
                    f"resource {link['calendar_resource_id']} not on this event type's calendar"
                )
        existing = (
            (
                await self.db.execute(
                    select(EventTypeResource).where(
                        EventTypeResource.event_type_id == event_type.id
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in existing:
            await self.db.delete(row)
        await self.db.flush()
        seen: dict[uuid.UUID, int] = {}
        for link in links:
            seen[link["calendar_resource_id"]] = link["quantity_required"]
        for resource_id, quantity in seen.items():
            self.db.add(
                EventTypeResource(
                    event_type_id=event_type.id,
                    calendar_resource_id=resource_id,
                    quantity_required=quantity,
                )
            )
        await self.db.flush()
        return len(seen)

    async def list_availability(self, calendar_id: uuid.UUID) -> list[AvailabilitySchedule]:
        await require_calendar(self.db, self.scope.organization_id, calendar_id)
        return list(
            (
                await self.db.execute(
                    select(AvailabilitySchedule).where(
                        AvailabilitySchedule.calendar_id == calendar_id,
                        AvailabilitySchedule.org_id == self.scope.organization_id,
                    )
                )
            )
            .scalars()
            .all()
        )

    async def set_availability(
        self,
        calendar_id: uuid.UUID,
        *,
        member_user_id: uuid.UUID | None,
        timezone: str,
        weekly: list[dict],
        overrides: list[dict],
    ) -> uuid.UUID:
        calendar = await require_calendar(self.db, self.scope.organization_id, calendar_id)
        existing = (
            await self.db.execute(
                select(AvailabilitySchedule).where(
                    AvailabilitySchedule.calendar_id == calendar_id,
                    AvailabilitySchedule.org_id == self.scope.organization_id,
                    AvailabilitySchedule.member_user_id == member_user_id
                    if member_user_id is not None
                    else AvailabilitySchedule.member_user_id.is_(None),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.timezone = timezone
            existing.weekly = weekly
            existing.overrides = overrides
            schedule = existing
        else:
            schedule = AvailabilitySchedule(
                org_id=self.scope.organization_id,
                calendar_id=calendar.id,
                member_user_id=member_user_id,
                timezone=timezone,
                weekly=weekly,
                overrides=overrides,
            )
            self.db.add(schedule)
        await self.db.flush()
        return schedule.id
