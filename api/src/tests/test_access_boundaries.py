from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from src.app import create_app
from src.core.database import get_db
from src.core.dependencies import get_current_org
from src.core.permissions import _effective_matrix, matrix_allows


@pytest.mark.asyncio
@pytest.mark.parametrize("client,path", [(True, "/staff"), (False, "/calls")])
async def test_restricted_routes_stop_before_storage(client, path):
    app = create_app()
    member = SimpleNamespace(
        is_client=client, role="admin" if client else "member", permission_set_id=None
    )
    context = SimpleNamespace(member=member, org=SimpleNamespace(settings={}))
    database = AsyncMock()
    app.dependency_overrides[get_current_org] = lambda: context
    app.dependency_overrides[get_db] = lambda: database
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="https://example.com",
    ) as session:
        response = await session.get("/api/v1" + path)
    assert response.status_code == 403
    if client:
        assert response.json()["detail"] == "outside client window"
    database.execute.assert_not_called()


@pytest.mark.parametrize("role,allowed", [("admin", True), ("owner", True), ("member", False)])
def test_missing_permission_set(role, allowed):
    matrix = _effective_matrix(SimpleNamespace(role=role), None)
    assert matrix_allows(matrix, "contacts", "edit") is allowed


@pytest.mark.asyncio
async def test_new_staff_member_receives_standard_user_set(monkeypatch):
    from unittest.mock import Mock
    from uuid import uuid4
    from src.services.administration import _staff

    database = AsyncMock()
    database.add = Mock()
    scope = SimpleNamespace(db=database, organization_id=uuid4())
    standard = SimpleNamespace(name="Standard User", id=uuid4())
    monkeypatch.setattr(_staff, "ensure_default_sets", AsyncMock(return_value=[standard]))
    monkeypatch.setattr(_staff, "lookup_user_id", AsyncMock(return_value=uuid4()))
    monkeypatch.setattr(_staff, "get_member", AsyncMock(return_value=None))
    await _staff.StaffWorkflows(scope).invite(
        email="member@example.com",
        role="member",
        is_client=False,
        configured=True,
        create_user=None,
        mint_link=None,
        deliver=None,
        phone=None,
        org_name="Example",
        redirect_to="",
        login_url="",
    )
    assert database.add.call_args.args[0].permission_set_id == standard.id


@pytest.mark.asyncio
async def test_client_service_guards_run_before_storage():
    from src.routes.pm import require_platform_org
    from src.services._errors import Forbidden
    from src.services.administration._feature_flags import FeatureFlagWorkflows
    from src.services.administration._staff import StaffWorkflows
    from fastapi import HTTPException

    member = SimpleNamespace(is_client=True)
    platform = SimpleNamespace(org_type="platform")
    scope = SimpleNamespace(db=AsyncMock(), viewer=member, organization=platform)
    with pytest.raises(Forbidden):
        await StaffWorkflows(scope).list()
    with pytest.raises(Forbidden):
        await FeatureFlagWorkflows(scope).put_overrides({}, None)
    with pytest.raises(HTTPException) as denied:
        await require_platform_org(SimpleNamespace(member=member, org=platform))
    assert denied.value.status_code == 403
    scope.db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_team_chat_selects_only_staff_memberships():
    from uuid import uuid4
    from sqlalchemy import create_engine
    from src.services.team_chat import resolve_team_org

    user, platform, agency = uuid4(), uuid4(), uuid4()
    with create_engine("sqlite://").connect() as conn:
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS crm")
        conn.exec_driver_sql("CREATE TABLE crm.organizations (id TEXT, org_type TEXT)")
        conn.exec_driver_sql(
            "CREATE TABLE crm.org_members (org_id TEXT, user_id TEXT, is_client BOOLEAN)"
        )
        conn.exec_driver_sql(
            "INSERT INTO crm.organizations VALUES (?, 'platform'), (?, 'agency')",
            (platform.hex, agency.hex),
        )
        conn.exec_driver_sql(
            "INSERT INTO crm.org_members VALUES (?, ?, 1)", (platform.hex, user.hex)
        )
        database = SimpleNamespace(execute=AsyncMock(side_effect=conn.execute))
        assert await resolve_team_org(database, user) is None
        conn.exec_driver_sql("INSERT INTO crm.org_members VALUES (?, ?, 0)", (agency.hex, user.hex))
        assert await resolve_team_org(database, user) == agency
