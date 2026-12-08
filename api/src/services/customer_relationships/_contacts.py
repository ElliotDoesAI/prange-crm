from __future__ import annotations
import csv
import io
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from src.core.models.crm import Contact, Opportunity, Stage
from src.core.models.organization import Organization, OrgMember
from src.core.permissions import audit
from src.core.scope import Scope
from src.services import contact_filters as cf
from src.services._errors import BadRequest, Conflict, InvalidInput, NotFound, PayloadTooLarge
from src.services.automations import emit_event

logger = logging.getLogger(__name__)
_IMPORT_FIELDS = {"first_name", "last_name", "phone", "email", "company", "source", "notes", "tags"}


@dataclass(frozen=True, slots=True)
class ContactPage:
    contacts: list[Contact]
    total: int
    owners: dict[uuid.UUID, str | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ContactImportResult:
    total_rows: int
    created: int
    updated: int
    skipped: int
    errors: list[dict]


def normalize_phone(phone: str | None) -> str | None:
    if phone is None:
        return None
    stripped = re.sub("[\\s\\-()]", "", phone)
    if not stripped:
        return None
    digits = stripped.lstrip("+")
    if len(digits) == 10 and digits.isdigit():
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1") and digits.isdigit():
        return "+" + digits
    return stripped


def _split_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [tag.strip() for tag in re.split("[;,]", raw) if tag.strip()]


class ContactWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _exact_company(self, statement, company: str | None):
        needle = (company or "").strip()
        if not needle:
            return statement
        return statement.where(func.lower(func.trim(Contact.company)) == needle.lower())

    async def _owner_names(self, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str | None]:
        ids = [user_id for user_id in user_ids if user_id is not None]
        if not ids:
            return {}
        member_ids = (
            (
                await self.db.execute(
                    select(OrgMember.user_id).where(
                        OrgMember.org_id == self.scope.organization_id, OrgMember.user_id.in_(ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        if not member_ids:
            return {}
        try:
            async with self.db.begin_nested():
                rows = (
                    await self.db.execute(
                        text("select id, email from auth.users where id = ANY(:ids)"),
                        {"ids": list(member_ids)},
                    )
                ).all()
        except Exception:
            return {user_id: None for user_id in member_ids}
        emails = {row.id: row.email for row in rows}
        return {user_id: emails.get(user_id) for user_id in member_ids}

    async def list(
        self, *, q: str | None, tag: str | None, company: str | None = None, limit: int, offset: int
    ) -> ContactPage:
        statement = self.scope.select(Contact)
        if tag:
            statement = statement.where(Contact.tags.contains([tag]))
        statement = self._exact_company(statement, company)
        if q:
            pattern = f"%{q}%"
            statement = statement.where(
                or_(
                    Contact.first_name.ilike(pattern),
                    Contact.last_name.ilike(pattern),
                    Contact.phone.ilike(pattern),
                    Contact.company.ilike(pattern),
                    Contact.email.ilike(pattern),
                )
            )
        result = await self.db.execute(
            statement.add_columns(func.count().over().label("total_count"))
            .order_by(Contact.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = result.all()
        contacts = [row[0] for row in rows]
        if rows:
            total = int(rows[0].total_count)
        elif offset > 0:
            total = int(
                (
                    await self.db.execute(select(func.count()).select_from(statement.subquery()))
                ).scalar_one()
            )
        else:
            total = 0
        owners = await self._owner_names(
            {contact.assigned_to for contact in contacts if contact.assigned_to is not None}
        )
        return ContactPage(contacts=contacts, total=total, owners=owners)

    async def _require_assignable_member(self, assigned_to) -> None:
        if assigned_to is None:
            return
        member = (
            await self.db.execute(
                select(OrgMember.user_id).where(
                    OrgMember.org_id == self.scope.organization_id, OrgMember.user_id == assigned_to
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise InvalidInput("assigned_to must be a member of this organization")

    def _owner_for_new_contact(self, requested):
        if not self.scope.viewer.restricts_assigned_data:
            return requested
        if requested is not None and requested != self.scope.viewer.assignment_user_id:
            raise InvalidInput("assigned_to must be your own user id")
        return self.scope.viewer.assignment_user_id

    async def create(self, values: dict[str, Any]) -> Contact:
        assigned_to = self._owner_for_new_contact(values.get("assigned_to"))
        await self._require_assignable_member(assigned_to)
        contact = Contact(
            org_id=self.scope.organization_id,
            first_name=values.get("first_name"),
            last_name=values.get("last_name"),
            phone=normalize_phone(values.get("phone")),
            email=values.get("email"),
            company=values.get("company"),
            source=values.get("source"),
            tags=values.get("tags") if values.get("tags") is not None else [],
            assigned_to=assigned_to,
            notes=values.get("notes"),
            **{"created_by": self.scope.actor, "updated_by": self.scope.actor}
            if hasattr(Contact, "created_by")
            else {},
        )
        self.db.add(contact)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("contact with this phone already exists") from exc
        await self.db.refresh(contact)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="contact_created",
            impersonated=self.scope.impersonating,
            target_type="contact",
            target_id=str(contact.id),
            meta={"phone": contact.phone, "email": contact.email},
        )
        await emit_event(
            self.db,
            org_id=self.scope.organization_id,
            event="lead_created",
            data={
                "contact_id": str(contact.id),
                "first_name": contact.first_name,
                "last_name": contact.last_name,
                "phone": contact.phone,
                "email": contact.email,
                "source": contact.source,
            },
        )
        return contact

    async def import_csv(
        self, *, raw: bytes, mapping: str, tags: str, source: str
    ) -> ContactImportResult:
        try:
            field_map: dict[str, str] = json.loads(mapping)
            default_tags: list[str] = json.loads(tags)
        except (json.JSONDecodeError, TypeError) as exc:
            raise BadRequest("mapping/tags must be valid JSON") from exc
        if not isinstance(field_map, dict) or not field_map:
            raise BadRequest("mapping must be a non-empty object")
        for target in field_map.values():
            if target not in _IMPORT_FIELDS and (not target.startswith("custom.")):
                raise BadRequest(f"unknown mapping target: {target}")
        if len(raw) > 10 * 1024 * 1024:
            raise PayloadTooLarge("CSV larger than 10MB")
        try:
            text_data = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text_data = raw.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text_data))
        created = updated = skipped = total = 0
        errors: list[dict] = []
        seen_phone: dict[str, Contact] = {}
        seen_email: dict[str, Contact] = {}
        for line_no, row in enumerate(reader, start=2):
            total += 1
            try:
                data: dict[str, str | None] = {}
                custom: dict[str, str] = {}
                row_tags: list[str] = []
                for header, target in field_map.items():
                    value = (row.get(header) or "").strip()
                    if not value:
                        continue
                    if target == "tags":
                        row_tags = _split_tags(value)
                    elif target.startswith("custom."):
                        custom[target[len("custom.") :]] = value
                    else:
                        data[target] = value
                phone = normalize_phone(data.get("phone"))
                email = (data.get("email") or "").strip().lower() or None
                if not phone and (not email):
                    skipped += 1
                    continue
                contact: Contact | None = None
                if phone:
                    contact = seen_phone.get(phone)
                    if contact is None:
                        contact = (
                            await self.db.execute(
                                self.scope.select(Contact).where(Contact.phone == phone)
                            )
                        ).scalar_one_or_none()
                if contact is None and email:
                    contact = seen_email.get(email)
                    if contact is None:
                        contact = (
                            await self.db.execute(
                                self.scope.select(Contact).where(Contact.email == email)
                            )
                        ).scalar_one_or_none()
                merged_tags = list(dict.fromkeys([*(row_tags or []), *default_tags]))
                if contact is None and await self._taken_elsewhere(phone, email):
                    skipped += 1
                    errors.append(
                        {"row": line_no, "error": "contact already exists in this organization"}
                    )
                    continue
                if contact is None:
                    contact = await self._insert_row(
                        data=data,
                        phone=phone,
                        email=email,
                        tags=merged_tags,
                        custom=custom,
                        source=source,
                    )
                    created += 1
                else:
                    await self._merge_row(
                        contact,
                        data=data,
                        phone=phone,
                        email=email,
                        tags=merged_tags,
                        custom=custom,
                    )
                    updated += 1
                if phone:
                    seen_phone[phone] = contact
                if email:
                    seen_email[email] = contact
            except Exception as exc:
                errors.append({"row": line_no, "error": str(exc)[:200]})
        logger.info(
            "contacts.import org=%s total=%s created=%s updated=%s skipped=%s errors=%s",
            self.scope.organization_id,
            total,
            created,
            updated,
            skipped,
            len(errors),
        )
        if created or updated:
            touched_ids: list[str] = []
            seen: set = set()
            for contact in (*seen_phone.values(), *seen_email.values()):
                if contact.id is not None and contact.id not in seen:
                    seen.add(contact.id)
                    touched_ids.append(str(contact.id))
            await audit(
                self.db,
                org_id=self.scope.organization_id,
                actor_user_id=self.scope.user_id,
                action="contact_created",
                impersonated=self.scope.impersonating,
                target_type="contact",
                meta={
                    "count": created + updated,
                    "created": created,
                    "updated": updated,
                    "ids": touched_ids[:50],
                },
            )
        return ContactImportResult(
            total_rows=total, created=created, updated=updated, skipped=skipped, errors=errors[:50]
        )

    async def _taken_elsewhere(self, phone: str | None, email: str | None) -> bool:
        if not self.scope.viewer.restricts_assigned_data:
            return False
        clauses = []
        if phone:
            clauses.append(Contact.phone == phone)
        if email:
            clauses.append(Contact.email == email)
        if not clauses:
            return False
        found = (
            await self.db.execute(
                select(Contact.id).where(
                    Contact.org_id == self.scope.organization_id, or_(*clauses)
                )
            )
        ).first()
        return found is not None

    async def _insert_row(
        self,
        *,
        data: dict[str, str | None],
        phone: str | None,
        email: str | None,
        tags: list[str],
        custom: dict[str, str],
        source: str,
    ) -> Contact:
        async with self.db.begin_nested():
            contact = Contact(
                org_id=self.scope.organization_id,
                first_name=data.get("first_name"),
                last_name=data.get("last_name"),
                phone=phone,
                email=email,
                company=data.get("company"),
                source=data.get("source") or source,
                notes=data.get("notes"),
                tags=tags,
                custom=custom or {},
                assigned_to=self._owner_for_new_contact(None),
                created_by=self.scope.actor,
                updated_by=self.scope.actor,
            )
            self.db.add(contact)
            await self.db.flush()
        return contact

    async def _merge_row(
        self,
        contact: Contact,
        *,
        data: dict[str, str | None],
        phone: str | None,
        email: str | None,
        tags: list[str],
        custom: dict[str, str],
    ) -> None:
        phone_is_free = False
        if phone and (not contact.phone):
            clash = (
                await self.db.execute(
                    select(Contact.id).where(
                        Contact.org_id == self.scope.organization_id, Contact.phone == phone
                    )
                )
            ).scalar_one_or_none()
            phone_is_free = clash is None
        try:
            async with self.db.begin_nested():
                for field in ("first_name", "last_name", "company", "notes"):
                    if data.get(field) and (not getattr(contact, field)):
                        setattr(contact, field, data[field])
                contact.updated_by = self.scope.actor
                if email and (not contact.email):
                    contact.email = email
                if phone_is_free:
                    contact.phone = phone
                if tags:
                    contact.tags = list(dict.fromkeys([*(contact.tags or []), *tags]))
                if custom:
                    contact.custom = {**(contact.custom or {}), **custom}
                await self.db.flush()
        except SQLAlchemyError:
            await self.db.refresh(contact)
            raise

    async def search(
        self,
        *,
        query: dict | None,
        q: str | None,
        company: str | None = None,
        limit: int,
        offset: int,
    ) -> ContactPage:
        try:
            clean = cf.validate_query(query)
        except ValueError as exc:
            raise InvalidInput(str(exc)) from exc
        statement = self.scope.select(Contact)
        where = cf.build_where(clean, Contact)
        if where is not None:
            statement = statement.where(where)
        statement = self._exact_company(statement, company)
        if q:
            pattern = f"%{q}%"
            statement = statement.where(
                or_(
                    Contact.first_name.ilike(pattern),
                    Contact.last_name.ilike(pattern),
                    Contact.phone.ilike(pattern),
                    Contact.company.ilike(pattern),
                    Contact.email.ilike(pattern),
                )
            )
        total = int(
            (
                await self.db.execute(select(func.count()).select_from(statement.subquery()))
            ).scalar_one()
        )
        contacts = (
            (
                await self.db.execute(
                    statement.order_by(Contact.created_at.desc()).limit(limit).offset(offset)
                )
            )
            .scalars()
            .all()
        )
        owners = await self._owner_names(
            {contact.assigned_to for contact in contacts if contact.assigned_to is not None}
        )
        return ContactPage(contacts=list(contacts), total=total, owners=owners)

    def saved_views(self) -> list:
        settings = self.scope.organization.settings or {}
        return settings.get(cf.SAVED_VIEWS_KEY) or []

    async def replace_saved_views(
        self, views: list, expected_revision: str | None = None
    ) -> tuple[list[dict], str]:
        try:
            clean = cf.validate_saved_views(views)
        except ValueError as exc:
            raise InvalidInput(str(exc)) from exc
        org_id = self.scope.organization_id
        self.db.expire(self.scope.organization)
        org_row = (
            await self.db.execute(
                select(Organization)
                .where(Organization.id == org_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        settings = dict(org_row.settings or {})
        current = list(settings.get(cf.SAVED_VIEWS_KEY) or [])
        current_revision = cf.views_revision(current)
        if expected_revision is not None and expected_revision != current_revision:
            raise Conflict(
                {
                    "message": "Saved views changed. Reload and try again.",
                    "views": current,
                    "revision": current_revision,
                }
            )
        settings[cf.SAVED_VIEWS_KEY] = clean
        org_row.settings = settings
        await self.db.flush()
        return (clean, cf.views_revision(clean))

    async def opportunities(self, contact_id) -> list[tuple[Opportunity, str]]:
        await self.get(contact_id)
        statement = self.scope.restrict(
            select(Opportunity, Stage.name)
            .join(
                Stage,
                (Stage.id == Opportunity.stage_id) & (Stage.org_id == self.scope.organization_id),
            )
            .where(
                Opportunity.org_id == self.scope.organization_id,
                Opportunity.contact_id == contact_id,
            ),
            Opportunity,
        )
        rows = (await self.db.execute(statement.order_by(Opportunity.created_at.desc()))).all()
        return [(opportunity, stage_name) for opportunity, stage_name in rows]

    async def get(self, contact_id) -> Contact:
        contact = (
            await self.db.execute(
                select(Contact).where(
                    Contact.id == contact_id, Contact.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if contact is None or not self.scope.can_see(contact.assigned_to):
            raise NotFound("contact not found")
        return contact

    async def update(self, contact_id, fields: dict[str, Any]) -> Contact:
        contact = await self.get(contact_id)
        values = dict(fields)
        if "phone" in values:
            values["phone"] = normalize_phone(values["phone"])
        if "assigned_to" in values:
            values["assigned_to"] = self._owner_for_new_contact(values["assigned_to"])
            await self._require_assignable_member(values["assigned_to"])
        for key, value in values.items():
            setattr(contact, key, value)
        contact.updated_by = self.scope.actor
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("contact with this phone already exists") from exc
        await self.db.refresh(contact)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="contact_updated",
            impersonated=self.scope.impersonating,
            target_type="contact",
            target_id=str(contact.id),
            meta={"fields": sorted(values.keys())},
        )
        return contact

    async def delete(self, contact_id) -> None:
        contact = await self.get(contact_id)
        await self.db.delete(contact)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="contact_deleted",
            impersonated=self.scope.impersonating,
            target_type="contact",
            target_id=str(contact_id),
        )
