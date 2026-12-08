from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.core.database import bind_named_system, set_rls_org


@pytest.mark.asyncio
async def test_unknown_system_path_never_executes_sql():
    session = AsyncMock()
    with pytest.raises(ValueError):
        await bind_named_system(session, "request")
    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_tenant_binding_clears_system_access():
    session = SimpleNamespace(info={}, execute=AsyncMock())
    await bind_named_system(session, "public.slug")
    await set_rls_org(session, "tenant")
    sql, parameters = session.execute.await_args.args
    assert "'app.bypass_rls', 'off'" in str(sql)
    assert parameters == {"oid": "tenant"}


def test_every_database_bypass_requires_system_role():
    revision = Path(__file__).resolve().parents[2] / "alembic/versions/001_baseline.py"
    policies = [line for line in revision.read_text().splitlines() if "app.bypass_rls" in line]
    assert policies
    guarded = r"current_setting\('app.bypass_rls', true\) = 'on' AND pg_has_role\(current_user, to_regrole\('crm_system_access'\), 'MEMBER'\)"
    for policy in policies:
        assert "app.bypass_rls" not in re.sub(guarded, "", policy)
