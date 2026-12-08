from __future__ import annotations
from src.core.models.crm import Tenant


def engine_for_org(tenant: Tenant | None) -> str:
    cfg = (tenant.agent_config or {}).get("scheduling") or {} if tenant else {}
    engine = (cfg.get("engine") or "native").lower()
    return engine if engine in ("native", "calcom") else "native"
