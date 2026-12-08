from __future__ import annotations
import uuid
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SYSTEM_TAG_GROUPS = [
    ("Lifecycle", [("customer", "An existing customer."), ("follow-up", "A follow-up is due.")])
]


def system_tags() -> list[dict]:
    out: list[dict] = []
    for group, members in SYSTEM_TAG_GROUPS:
        for name, definition in members:
            out.append({"name": name, "definition": definition, "group": group})
    return out


def _system_index() -> dict[str, dict]:
    return {t["name"]: t for t in system_tags()}


def resolve_definition(
    name: str, system_idx: dict[str, dict], workflow_idx: dict[str, str], saved_desc: dict[str, str]
) -> tuple[str, str]:
    hit = system_idx.get(name)
    if hit is not None:
        return (hit["definition"], "system")
    if name.startswith("campaign-"):
        pat = system_idx.get("campaign-<slug>")
        if pat is not None:
            return (pat["definition"], "system")
    wf = workflow_idx.get(name)
    if wf is not None:
        return (f"Added by: {wf}", "workflow")
    desc = (saved_desc.get(name) or "").strip()
    if desc:
        return (desc, "manual")
    return ("Manually applied", "manual")


async def saved_descriptions(db: AsyncSession, org_id: uuid.UUID) -> dict[str, str]:
    rows = await db.execute(
        text(
            "SELECT name, description FROM crm.tags WHERE org_id = :org AND description IS NOT NULL AND description <> ''"
        ),
        {"org": str(org_id)},
    )
    return {r[0]: r[1] for r in rows.all()}


def _collect_add_tag_names(action: dict, out: dict[str, str], source: str) -> None:
    if not isinstance(action, dict):
        return
    if action.get("type") == "add_tag":
        tag = action.get("tag") or action.get("name")
        if isinstance(tag, str) and tag.strip():
            out.setdefault(tag.strip(), source)
    nested = action.get("action")
    if isinstance(nested, dict):
        _collect_add_tag_names(nested, out, source)


async def scan_workflow_tags(db: AsyncSession, org_id: uuid.UUID) -> dict[str, str]:
    idx: dict[str, str] = {}
    row = await db.execute(
        text("SELECT agent_config FROM crm.tenants WHERE org_id = :org"), {"org": str(org_id)}
    )
    cfg = row.scalar_one_or_none()
    if isinstance(cfg, dict):
        rules = (cfg.get("automations") or {}).get("rules") or []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            label = rule.get("key") or rule.get("name") or "an automation"
            for action in rule.get("actions") or []:
                _collect_add_tag_names(action, idx, str(label))
    rows = await db.execute(
        text(
            "SELECT r.meta, f.name FROM crm.funnel_logic_rule r JOIN crm.funnel f ON f.id = r.funnel_id WHERE r.org_id = :org AND r.action = 'tag'"
        ),
        {"org": str(org_id)},
    )
    for meta, fname in rows.all():
        tag = (meta or {}).get("tag") if isinstance(meta, dict) else None
        if isinstance(tag, str) and tag.strip():
            idx.setdefault(tag.strip(), str(fname or "a funnel"))
    rows = await db.execute(
        text("SELECT settings, name FROM crm.forms WHERE org_id = :org"), {"org": str(org_id)}
    )
    for settings, fname in rows.all():
        tags = (settings or {}).get("tags") if isinstance(settings, dict) else None
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str) and tag.strip():
                    idx.setdefault(tag.strip(), str(fname or "a form"))
    return idx


def workflow_rows(workflow_idx: dict[str, str]) -> list[dict]:
    return [
        {"name": name, "definition": f"Added by: {src}", "source": src}
        for name, src in sorted(workflow_idx.items())
    ]


async def distinct_contact_tags(db: AsyncSession, org_id: uuid.UUID) -> list[str]:
    rows = await db.execute(
        text(
            "SELECT DISTINCT jsonb_array_elements_text(tags) AS tag FROM crm.contacts WHERE org_id = :org AND tags IS NOT NULL AND jsonb_typeof(tags) = 'array' ORDER BY tag"
        ),
        {"org": str(org_id)},
    )
    return [r[0] for r in rows.all() if isinstance(r[0], str) and r[0].strip()]


async def build_inventory(db: AsyncSession, org_id: uuid.UUID) -> dict:
    system_idx = _system_index()
    workflow_idx = await scan_workflow_tags(db, org_id)
    saved_desc = await saved_descriptions(db, org_id)
    contact_names = await distinct_contact_tags(db, org_id)
    contacts_rows: list[dict] = []
    for name in contact_names:
        definition, source = resolve_definition(name, system_idx, workflow_idx, saved_desc)
        contacts_rows.append({"name": name, "definition": definition, "source": source})
    return {
        "system": system_tags(),
        "workflow": workflow_rows(workflow_idx),
        "contacts": contacts_rows,
    }
