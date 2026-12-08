from __future__ import annotations

NAMED_SYSTEM_PATHS: frozenset[str] = frozenset(
    {
        "team_attachments.expire",
        "webhooks.location_lookup",
        "webhooks.org_lookup",
        "billing.stripe_webhook",
        "ads.foreign_claim",
        "ads.seed_templates",
        "connectors",
        "onboarding",
        "ads",
        "hygiene",
        "automations",
        "email_sync",
        "agents",
        "agents.enrich_due",
        "geo",
        "attribution",
        "no_show",
        "worker.rls_probe",
        "public.slug",
        "team.membership",
        "auth.membership",
        "authority.platform_admin",
    }
)


def require_system_path(name: str) -> str:
    if name not in NAMED_SYSTEM_PATHS:
        raise ValueError(f"unknown RLS system path: {name}")
    return name
