from __future__ import annotations
import logging
import uuid
from typing import Any, Literal
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from src.core.models.crm import (
    CustomField,
    CustomFieldFolder,
    CustomObject,
    CustomValue,
    Pipeline,
    Stage,
    Tag,
    Tenant,
)
from src.core.models.permissions import PermissionSet
from src.core.models.scheduling import AvailabilitySchedule, Calendar, EventType

logger = logging.getLogger(__name__)
SNAPSHOT_SCHEMA_VERSION = 2
Strategy = Literal["override", "skip"]
ASSET_TYPES = (
    "pipelines",
    "tags",
    "custom_field_folders",
    "custom_fields",
    "custom_values",
    "custom_objects",
    "automations",
    "agent_voice",
    "kb_articles",
    "calendars",
    "proposal_templates",
    "permission_sets",
)


def _empty_report() -> dict[str, dict[str, int]]:
    return {t: {"created": 0, "overridden": 0, "skipped": 0} for t in ASSET_TYPES}


async def capture_bundle(db: AsyncSession, org_id: uuid.UUID) -> dict[str, Any]:
    pipelines = (
        (await db.execute(select(Pipeline).where(Pipeline.org_id == org_id))).scalars().all()
    )
    stages = (await db.execute(select(Stage).where(Stage.org_id == org_id))).scalars().all()
    tags = (await db.execute(select(Tag).where(Tag.org_id == org_id))).scalars().all()
    folders = (
        (await db.execute(select(CustomFieldFolder).where(CustomFieldFolder.org_id == org_id)))
        .scalars()
        .all()
    )
    fields = (
        (await db.execute(select(CustomField).where(CustomField.org_id == org_id))).scalars().all()
    )
    values = (
        (await db.execute(select(CustomValue).where(CustomValue.org_id == org_id))).scalars().all()
    )
    objects = (
        (await db.execute(select(CustomObject).where(CustomObject.org_id == org_id)))
        .scalars()
        .all()
    )
    calendars = (
        (await db.execute(select(Calendar).where(Calendar.org_id == org_id))).scalars().all()
    )
    event_types = (
        (await db.execute(select(EventType).where(EventType.org_id == org_id))).scalars().all()
    )
    availabilities = (
        (
            await db.execute(
                select(AvailabilitySchedule).where(AvailabilitySchedule.org_id == org_id)
            )
        )
        .scalars()
        .all()
    )
    perm_sets = (
        (await db.execute(select(PermissionSet).where(PermissionSet.org_id == org_id)))
        .scalars()
        .all()
    )
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    agent_config = tenant.agent_config or {} if tenant else {}
    kb_articles = await _capture_kb_articles(db, org_id)
    stages_by_pipeline: dict[str, list] = {}
    for s in stages:
        stages_by_pipeline.setdefault(str(s.pipeline_id), []).append(
            {"name": s.name, "position": s.position}
        )
    cal_slug_by_id = {str(c.id): c.slug for c in calendars}
    event_types_by_cal: dict[str, list] = {}
    for et in event_types:
        slug = cal_slug_by_id.get(str(et.calendar_id))
        if slug is None:
            continue
        event_types_by_cal.setdefault(slug, []).append(_event_type_dict(et))
    avail_by_cal: dict[str, list] = {}
    for av in availabilities:
        slug = cal_slug_by_id.get(str(av.calendar_id))
        if slug is None:
            continue
        avail_by_cal.setdefault(slug, []).append(
            {
                "timezone": av.timezone,
                "weekly": av.weekly,
                "overrides": av.overrides,
                "member_scoped": av.member_user_id is not None,
            }
        )
    automations = (agent_config.get("automations") or {}).get("rules") or []
    proposal_templates = (agent_config.get("proposals") or {}).get("templates") or []
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "pipelines": [
            {
                "name": p.name,
                "is_default": p.is_default,
                "stages": sorted(
                    stages_by_pipeline.get(str(p.id), []), key=lambda x: x["position"]
                ),
            }
            for p in pipelines
        ],
        "tags": [{"name": t.name, "color": t.color} for t in tags],
        "custom_field_folders": [
            {"name": f.name, "entity": f.entity, "position": f.position} for f in folders
        ],
        "custom_fields": [
            {
                "key": f.key,
                "label": f.label,
                "field_type": f.field_type,
                "entity": f.entity,
                "options": f.options,
                "position": f.position,
            }
            for f in fields
        ],
        "custom_values": [{"key": v.key, "value": v.value, "folder": v.folder} for v in values],
        "custom_objects": [
            {
                "key": o.key,
                "name": o.name,
                "plural_name": o.plural_name,
                "description": o.description,
                "icon": o.icon,
                "primary_field": o.primary_field,
                "fields": o.fields,
            }
            for o in objects
        ],
        "automations": automations,
        "agent_voice": agent_config.get("voice") or {},
        "kb_articles": kb_articles,
        "calendars": [
            {
                **_calendar_dict(c),
                "event_types": event_types_by_cal.get(c.slug, []),
                "availability": avail_by_cal.get(c.slug, []),
            }
            for c in calendars
        ],
        "proposal_templates": proposal_templates,
        "permission_sets": [
            {
                "name": ps.name,
                "description": ps.description,
                "role_kind": ps.role_kind,
                "matrix": ps.matrix,
                "is_system": ps.is_system,
            }
            for ps in perm_sets
        ],
    }


async def _capture_kb_articles(db: AsyncSession, org_id: uuid.UUID) -> list[dict]:
    try:
        from src.core.models.kb import KbArticle

        rows = (
            (await db.execute(select(KbArticle).where(KbArticle.org_id == org_id))).scalars().all()
        )
        return [{"title": a.title, "content": a.content, "status": a.status} for a in rows]
    except Exception:
        logger.exception("snapshot.kb_capture_failed org=%s", org_id)
        return []


def _calendar_dict(c: Calendar) -> dict:
    return {
        "name": c.name,
        "description": c.description,
        "slug": c.slug,
        "calendar_type": c.calendar_type,
        "rr_strategy": c.rr_strategy,
        "auto_confirm": c.auto_confirm,
        "is_active": c.is_active,
        "widget_config": c.widget_config,
        "confirmation_config": c.confirmation_config,
    }


def _event_type_dict(et: EventType) -> dict:
    return {
        "name": et.name,
        "slug": et.slug,
        "description": et.description,
        "duration_min": et.duration_min,
        "slot_interval_min": et.slot_interval_min,
        "pre_buffer_min": et.pre_buffer_min,
        "post_buffer_min": et.post_buffer_min,
        "min_notice_min": et.min_notice_min,
        "booking_range_days": et.booking_range_days,
        "per_slot_cap": et.per_slot_cap,
        "per_day_cap": et.per_day_cap,
        "location_config": et.location_config,
        "form_fields": et.form_fields,
        "allow_reschedule": et.allow_reschedule,
        "allow_cancel": et.allow_cancel,
        "is_active": et.is_active,
    }


def counts(payload: dict) -> dict:
    out: dict[str, int] = {}
    for t in ASSET_TYPES:
        v = payload.get(t)
        if t in ("agent_voice",):
            out[t] = 1 if v else 0
        elif isinstance(v, list):
            out[t] = len(v)
        else:
            out[t] = 0
    return out


def normalize_strategies(
    raw: dict[str, str] | None, default: Strategy = "skip"
) -> dict[str, Strategy]:
    out: dict[str, Strategy] = {}
    raw = raw or {}
    for t in ASSET_TYPES:
        s = str(raw.get(t) or default).strip().lower()
        out[t] = "override" if s == "override" else "skip"
    return out


async def apply_bundle(
    db: AsyncSession,
    *,
    target_org_id: uuid.UUID,
    payload: dict[str, Any],
    strategies: dict[str, Strategy],
) -> dict[str, dict[str, int]]:
    report = _empty_report()
    await _apply_pipelines(db, target_org_id, payload, strategies["pipelines"], report)
    await _apply_tags(db, target_org_id, payload, strategies["tags"], report)
    folder_id_by_name = await _apply_folders(
        db, target_org_id, payload, strategies["custom_field_folders"], report
    )
    await _apply_custom_fields(
        db, target_org_id, payload, strategies["custom_fields"], report, folder_id_by_name
    )
    await _apply_custom_values(db, target_org_id, payload, strategies["custom_values"], report)
    await _apply_custom_objects(db, target_org_id, payload, strategies["custom_objects"], report)
    await _apply_agent_config(db, target_org_id, payload, strategies, report)
    await _apply_kb_articles(db, target_org_id, payload, strategies["kb_articles"], report)
    await _apply_calendars(db, target_org_id, payload, strategies["calendars"], report)
    await _apply_permission_sets(db, target_org_id, payload, strategies["permission_sets"], report)
    await db.flush()
    return report


async def _apply_pipelines(db, org_id, payload, strategy, report) -> None:
    existing = {
        p.name: p
        for p in (await db.execute(select(Pipeline).where(Pipeline.org_id == org_id)))
        .scalars()
        .all()
    }
    for p in payload.get("pipelines", []) or []:
        cur = existing.get(p["name"])
        if cur is not None:
            report["pipelines"]["skipped"] += 1
            continue
        pipeline = Pipeline(org_id=org_id, name=p["name"], is_default=False)
        db.add(pipeline)
        await db.flush()
        for s in p.get("stages", []):
            db.add(
                Stage(
                    org_id=org_id,
                    pipeline_id=pipeline.id,
                    name=s["name"],
                    position=s.get("position", 0),
                )
            )
        report["pipelines"]["created"] += 1


async def _apply_tags(db, org_id, payload, strategy, report) -> None:
    existing = {
        t.name: t
        for t in (await db.execute(select(Tag).where(Tag.org_id == org_id))).scalars().all()
    }
    for t in payload.get("tags", []) or []:
        cur = existing.get(t["name"])
        if cur is not None:
            if strategy == "skip":
                report["tags"]["skipped"] += 1
                continue
            cur.color = t.get("color")
            report["tags"]["overridden"] += 1
            continue
        db.add(Tag(org_id=org_id, name=t["name"], color=t.get("color")))
        report["tags"]["created"] += 1


async def _apply_folders(db, org_id, payload, strategy, report) -> dict[str, uuid.UUID]:
    existing = {
        f.name: f
        for f in (
            await db.execute(select(CustomFieldFolder).where(CustomFieldFolder.org_id == org_id))
        )
        .scalars()
        .all()
    }
    name_to_id: dict[str, uuid.UUID] = {n: f.id for n, f in existing.items()}
    for f in payload.get("custom_field_folders", []) or []:
        cur = existing.get(f["name"])
        if cur is not None:
            if strategy == "override":
                cur.entity = f.get("entity", "contact")
                cur.position = f.get("position", 0)
                report["custom_field_folders"]["overridden"] += 1
            else:
                report["custom_field_folders"]["skipped"] += 1
            continue
        folder = CustomFieldFolder(
            org_id=org_id,
            name=f["name"],
            entity=f.get("entity", "contact"),
            position=f.get("position", 0),
        )
        db.add(folder)
        await db.flush()
        name_to_id[f["name"]] = folder.id
        report["custom_field_folders"]["created"] += 1
    return name_to_id


async def _apply_custom_fields(db, org_id, payload, strategy, report, folder_id_by_name) -> None:
    existing = {
        f.key: f
        for f in (await db.execute(select(CustomField).where(CustomField.org_id == org_id)))
        .scalars()
        .all()
    }
    for f in payload.get("custom_fields", []) or []:
        cur = existing.get(f["key"])
        if cur is not None:
            if strategy == "override":
                cur.label = f["label"]
                cur.field_type = f.get("field_type", "text")
                cur.entity = f.get("entity", "contact")
                cur.options = f.get("options")
                cur.position = f.get("position", 0)
                report["custom_fields"]["overridden"] += 1
            else:
                report["custom_fields"]["skipped"] += 1
            continue
        db.add(
            CustomField(
                org_id=org_id,
                key=f["key"],
                label=f["label"],
                field_type=f.get("field_type", "text"),
                entity=f.get("entity", "contact"),
                options=f.get("options"),
                position=f.get("position", 0),
            )
        )
        report["custom_fields"]["created"] += 1


async def _apply_custom_values(db, org_id, payload, strategy, report) -> None:
    existing = {
        v.key: v
        for v in (await db.execute(select(CustomValue).where(CustomValue.org_id == org_id)))
        .scalars()
        .all()
    }
    for v in payload.get("custom_values", []) or []:
        cur = existing.get(v["key"])
        if cur is not None:
            if strategy == "override":
                cur.value = v.get("value", "")
                cur.folder = v.get("folder")
                report["custom_values"]["overridden"] += 1
            else:
                report["custom_values"]["skipped"] += 1
            continue
        db.add(
            CustomValue(
                org_id=org_id, key=v["key"], value=v.get("value", ""), folder=v.get("folder")
            )
        )
        report["custom_values"]["created"] += 1


async def _apply_custom_objects(db, org_id, payload, strategy, report) -> None:
    existing = {
        o.key: o
        for o in (await db.execute(select(CustomObject).where(CustomObject.org_id == org_id)))
        .scalars()
        .all()
    }
    for o in payload.get("custom_objects", []) or []:
        cur = existing.get(o["key"])
        if cur is not None:
            if strategy == "override":
                cur.name = o["name"]
                cur.plural_name = o["plural_name"]
                cur.description = o.get("description")
                cur.icon = o.get("icon")
                cur.primary_field = o.get("primary_field")
                cur.fields = o.get("fields") or []
                report["custom_objects"]["overridden"] += 1
            else:
                report["custom_objects"]["skipped"] += 1
            continue
        db.add(
            CustomObject(
                org_id=org_id,
                key=o["key"],
                name=o["name"],
                plural_name=o["plural_name"],
                description=o.get("description"),
                icon=o.get("icon"),
                primary_field=o.get("primary_field"),
                fields=o.get("fields") or [],
            )
        )
        report["custom_objects"]["created"] += 1


async def _apply_agent_config(db, org_id, payload, strategies, report) -> None:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        for t in ("automations", "agent_voice", "proposal_templates"):
            if payload.get(t):
                report[t]["skipped"] += 1
        return
    cfg = dict(tenant.agent_config or {})
    changed = False
    rules = payload.get("automations") or []
    if rules:
        existing_rules = (cfg.get("automations") or {}).get("rules") or []
        if existing_rules and strategies["automations"] == "skip":
            report["automations"]["skipped"] += len(rules)
        else:
            automations = dict(cfg.get("automations") or {})
            automations["rules"] = rules
            cfg["automations"] = automations
            key = "overridden" if existing_rules else "created"
            report["automations"][key] += len(rules)
            changed = True
    voice = payload.get("agent_voice") or {}
    if voice:
        if cfg.get("voice") and strategies["agent_voice"] == "skip":
            report["agent_voice"]["skipped"] += 1
        else:
            key = "overridden" if cfg.get("voice") else "created"
            new_voice = dict(voice)
            new_voice["enabled"] = False
            cfg["voice"] = new_voice
            report["agent_voice"][key] += 1
            changed = True
    templates = payload.get("proposal_templates") or []
    if templates:
        existing_tpls = (cfg.get("proposals") or {}).get("templates") or []
        if existing_tpls and strategies["proposal_templates"] == "skip":
            report["proposal_templates"]["skipped"] += len(templates)
        else:
            proposals = dict(cfg.get("proposals") or {})
            proposals["templates"] = templates
            cfg["proposals"] = proposals
            key = "overridden" if existing_tpls else "created"
            report["proposal_templates"][key] += len(templates)
            changed = True
    if changed:
        tenant.agent_config = cfg
        flag_modified(tenant, "agent_config")
        await db.flush()


async def _apply_kb_articles(db, org_id, payload, strategy, report) -> None:
    arts = payload.get("kb_articles") or []
    if not arts:
        return
    try:
        from src.core.models.kb import KbArticle
        from src.services import kb as kb_service
    except Exception:
        logger.exception("snapshot.kb_apply_import_failed org=%s", org_id)
        for _ in arts:
            report["kb_articles"]["skipped"] += 1
        return
    existing = {
        a.title: a
        for a in (await db.execute(select(KbArticle).where(KbArticle.org_id == org_id)))
        .scalars()
        .all()
    }
    for a in arts:
        title = (a.get("title") or "").strip()
        if not title:
            continue
        cur = existing.get(title)
        if cur is not None:
            if strategy == "skip":
                report["kb_articles"]["skipped"] += 1
                continue
            cur.content = a.get("content") or ""
            cur.status = a.get("status") or "active"
            await db.flush()
            await kb_service.index_article(db, cur)
            report["kb_articles"]["overridden"] += 1
            continue
        article = KbArticle(
            org_id=org_id,
            title=title,
            content=a.get("content") or "",
            status=a.get("status") or "active",
        )
        db.add(article)
        await db.flush()
        await kb_service.index_article(db, article)
        report["kb_articles"]["created"] += 1


async def _apply_calendars(db, org_id, payload, strategy, report) -> None:
    cals = payload.get("calendars") or []
    if not cals:
        return
    existing = {
        c.slug: c
        for c in (await db.execute(select(Calendar).where(Calendar.org_id == org_id)))
        .scalars()
        .all()
    }
    for c in cals:
        slug = c.get("slug")
        if not slug:
            continue
        cur = existing.get(slug)
        if cur is not None:
            if strategy == "skip":
                report["calendars"]["skipped"] += 1
                continue
            for k in (
                "name",
                "description",
                "calendar_type",
                "rr_strategy",
                "auto_confirm",
                "is_active",
                "widget_config",
                "confirmation_config",
            ):
                if k in c:
                    setattr(cur, k, c[k])
            await _apply_event_types(db, org_id, cur, c.get("event_types") or [], strategy)
            await _replace_availability(db, org_id, cur, c.get("availability") or [])
            report["calendars"]["overridden"] += 1
            continue
        cal = Calendar(
            org_id=org_id,
            name=c.get("name") or slug,
            description=c.get("description"),
            slug=slug,
            calendar_type=c.get("calendar_type") or "round_robin",
            rr_strategy=c.get("rr_strategy") or "availability",
            auto_confirm=c.get("auto_confirm", True),
            is_active=c.get("is_active", True),
            widget_config=c.get("widget_config"),
            confirmation_config=c.get("confirmation_config"),
        )
        db.add(cal)
        await db.flush()
        await _apply_event_types(db, org_id, cal, c.get("event_types") or [], strategy)
        await _replace_availability(db, org_id, cal, c.get("availability") or [])
        report["calendars"]["created"] += 1


async def _apply_event_types(db, org_id, cal: Calendar, ets: list[dict], strategy: str) -> None:
    existing = {
        et.slug: et
        for et in (await db.execute(select(EventType).where(EventType.calendar_id == cal.id)))
        .scalars()
        .all()
    }
    fields = (
        "name",
        "description",
        "duration_min",
        "slot_interval_min",
        "pre_buffer_min",
        "post_buffer_min",
        "min_notice_min",
        "booking_range_days",
        "per_slot_cap",
        "per_day_cap",
        "location_config",
        "form_fields",
        "allow_reschedule",
        "allow_cancel",
        "is_active",
    )
    for e in ets:
        slug = e.get("slug")
        if not slug:
            continue
        cur = existing.get(slug)
        if cur is not None:
            if strategy == "override":
                for k in fields:
                    if k in e:
                        setattr(cur, k, e[k])
            continue
        kwargs = {k: e[k] for k in fields if k in e}
        kwargs.setdefault("name", slug)
        db.add(EventType(org_id=org_id, calendar_id=cal.id, slug=slug, **kwargs))
    await db.flush()


async def _replace_availability(db, org_id, cal: Calendar, avails: list[dict]) -> None:
    await db.execute(delete(AvailabilitySchedule).where(AvailabilitySchedule.calendar_id == cal.id))
    seen_default = False
    for av in avails:
        if seen_default:
            break
        db.add(
            AvailabilitySchedule(
                org_id=org_id,
                calendar_id=cal.id,
                member_user_id=None,
                timezone=av.get("timezone") or "UTC",
                weekly=av.get("weekly") or [],
                overrides=av.get("overrides") or [],
            )
        )
        seen_default = True
    await db.flush()


async def _apply_permission_sets(db, org_id, payload, strategy, report) -> None:
    sets = payload.get("permission_sets") or []
    if not sets:
        return
    existing = {
        ps.name: ps
        for ps in (await db.execute(select(PermissionSet).where(PermissionSet.org_id == org_id)))
        .scalars()
        .all()
    }
    for ps in sets:
        name = ps.get("name")
        if not name:
            continue
        cur = existing.get(name)
        if cur is not None:
            if cur.is_system or strategy == "skip":
                report["permission_sets"]["skipped"] += 1
                continue
            cur.matrix = ps.get("matrix") or {}
            cur.description = ps.get("description")
            report["permission_sets"]["overridden"] += 1
            continue
        if ps.get("is_system"):
            report["permission_sets"]["skipped"] += 1
            continue
        db.add(
            PermissionSet(
                org_id=org_id,
                name=name,
                description=ps.get("description"),
                role_kind=ps.get("role_kind") or "account_user",
                matrix=ps.get("matrix") or {},
                is_system=False,
            )
        )
        report["permission_sets"]["created"] += 1
