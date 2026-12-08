import asyncio
import inspect
import logging
import os
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from src.core.config import settings
from src.core.rls_system_registry import require_system_path

logger = logging.getLogger(__name__)
_RLS_LISTENERS_ATTACHED = False
# Only server code can put this identity into session metadata.
_SYSTEM_BIND_KEY = object()


def create_engine() -> AsyncEngine:
    database_url = str(settings.database_url)
    is_pooler = ":6543" in database_url
    connect_args: dict = {}
    if is_pooler:
        connect_args = {
            "prepared_statement_cache_size": 0,
            "statement_cache_size": 0,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4()}__",
        }
    pre_ping = not is_pooler
    if settings.db_nullpool or settings.app_env == "development":
        return create_async_engine(
            database_url,
            echo=settings.debug,
            hide_parameters=True,
            pool_pre_ping=pre_ping,
            poolclass=NullPool,
            connect_args=connect_args,
        )
    return create_async_engine(
        database_url,
        echo=settings.debug,
        hide_parameters=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_pre_ping=pre_ping,
        connect_args=connect_args,
    )


_async_engine: AsyncEngine | None = None
_async_session_factory: async_sessionmaker[AsyncSession] | None = None
_engine_pid: int | None = None
_engine_loop_id: int | None = None


def get_async_engine() -> AsyncEngine:
    """Return a process- and event-loop-local async engine."""
    global _async_engine, _async_session_factory, _engine_pid, _engine_loop_id
    current_pid = os.getpid()
    try:
        current_loop_id: int | None = id(asyncio.get_running_loop())
    except RuntimeError:
        current_loop_id = None
    if (
        _async_engine is None
        or _async_session_factory is None
        or _engine_pid != current_pid
        or (_engine_loop_id != current_loop_id)
    ):
        if _async_engine is not None:
            try:
                if _engine_pid != current_pid:
                    _async_engine.sync_engine.dispose(close=False)
                else:
                    _async_engine.sync_engine.dispose()
            except Exception:
                pass
        _async_engine = create_engine()
        _async_session_factory = async_sessionmaker(
            bind=_async_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
        )
        _attach_rls_listeners(_async_engine, _async_session_factory)
        _engine_pid = current_pid
        _engine_loop_id = current_loop_id
    return _async_engine


def get_async_session_factory(
    *, system: str | None = None, rls_org_id: uuid.UUID | str | None = None
) -> async_sessionmaker[AsyncSession]:
    """Return a process-local async session factory."""
    get_async_engine()
    assert _async_session_factory is not None
    if system is not None and rls_org_id is not None:
        raise ValueError("pass only one of system or rls_org_id")
    if system is None and rls_org_id is None:
        return _async_session_factory
    if system is not None:
        require_system_path(system)
    return _NamedSessionFactory(_async_session_factory, system=system, rls_org_id=rls_org_id)


def _caller_frame() -> str:
    for rec in inspect.stack()[1:]:
        path = rec.filename.replace("\\", "/")
        if path.endswith("/core/database.py") or "/sqlalchemy/" in path:
            continue
        return f"{path}:{rec.lineno}:{rec.function}"
    return "unknown"


def _sync_info(session: object) -> dict:
    """Return a mutable info mapping for any session-shaped object."""
    sync = getattr(session, "sync_session", None)
    if sync is not None:
        info = getattr(sync, "info", None)
        if info is not None:
            return info
    if isinstance(session, Session):
        return session.info
    info = getattr(session, "info", None)
    if info is not None:
        return info
    return {}


class _NamedSessionFactory:
    def __init__(
        self,
        inner: async_sessionmaker[AsyncSession],
        *,
        system: str | None = None,
        rls_org_id: uuid.UUID | str | None = None,
    ) -> None:
        self._inner = inner
        self._system = system
        self._rls_org_id = None if rls_org_id is None else str(rls_org_id)

    def __call__(self, **kwargs: object) -> AsyncSession:
        session = self._inner(**kwargs) if kwargs else self._inner()
        info = session.sync_session.info
        info["rls_factory"] = "crm"
        info["rls_caller"] = _caller_frame()
        if self._system is not None:
            info["rls_bind"] = "system"
            info[_SYSTEM_BIND_KEY] = self._system
            logger.info("rls.system_bind name=%s caller=%s", self._system, info["rls_caller"])
        elif self._rls_org_id is not None:
            info["rls_bind"] = "org"
            info["rls_org_id"] = self._rls_org_id
        return session


def _attach_rls_listeners(engine: AsyncEngine, _factory: async_sessionmaker[AsyncSession]) -> None:
    global _RLS_LISTENERS_ATTACHED

    def _after_begin(session: Session, transaction: object, connection: object) -> None:
        if getattr(transaction, "parent", None) is not None:
            return
        info = session.info
        info.setdefault("rls_factory", "crm")
        info.setdefault("rls_caller", _caller_frame())
        info["rls_stmts"] = 0
        info["rls_txn_bound"] = False
        connection.info["rls_session"] = session
        info["rls_connection"] = connection
        system = info.get(_SYSTEM_BIND_KEY)
        org = info.get("rls_org_id")
        if system:
            connection.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
            info["rls_bind"] = "system"
            info["rls_txn_bound"] = True
        elif org:
            connection.execute(
                text(
                    "SELECT set_config('app.bypass_rls', 'off', true), set_config('app.current_org_id', :oid, true)"
                ),
                {"oid": str(org)},
            )
            info["rls_bind"] = "org"
            info["rls_txn_bound"] = True
        elif info.get("rls_bind") == "tripwire":
            connection.execute(
                text(
                    "SELECT set_config('app.current_org_id', '', true), set_config('app.bypass_rls', 'off', true)"
                )
            )
            info["rls_txn_bound"] = True

    def _after_cursor_execute(
        conn: object,
        cursor: object,
        statement: object,
        parameters: object,
        context: object,
        executemany: object,
    ) -> None:
        session = getattr(conn, "info", {}).get("rls_session")
        if session is None:
            return
        session.info["rls_stmts"] = session.info.get("rls_stmts", 0) + 1

    def _after_transaction_end(session: Session, transaction: object) -> None:
        parent = getattr(transaction, "parent", None)
        if parent is not None:
            return
        conn = session.info.pop("rls_connection", None)
        stmts = session.info.get("rls_stmts", 0)
        bound = session.info.get("rls_txn_bound")
        if stmts and (not bound):
            caller = session.info.get("rls_caller") or _caller_frame()
            logger.warning("rls.unbound_session caller=%s", caller)
        if conn is not None:
            try:
                conn_info = conn.info
            except Exception:
                conn_info = getattr(getattr(conn, "_dbapi_connection", None), "info", None)
            if conn_info is not None:
                conn_info.pop("rls_session", None)
        session.info["rls_stmts"] = 0
        session.info["rls_txn_bound"] = False

    event.listen(engine.sync_engine, "after_cursor_execute", _after_cursor_execute)
    if not _RLS_LISTENERS_ATTACHED:
        event.listen(Session, "after_begin", _after_begin)
        event.listen(Session, "after_transaction_end", _after_transaction_end)
        _RLS_LISTENERS_ATTACHED = True


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with get_async_session_factory()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_db_public() -> AsyncGenerator[AsyncSession, None]:
    async with get_async_session_factory()() as session:
        try:
            await bind_named_system(session, "public.slug")
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def get_db_context(
    *, rls_org_id: uuid.UUID | str | None = None, system: str | None = None
) -> AsyncGenerator[AsyncSession, None]:
    if rls_org_id is not None and system is not None:
        raise ValueError("pass only one of rls_org_id or system")
    async with get_async_session_factory()() as session:
        try:
            info = session.sync_session.info
            info["rls_factory"] = "crm"
            info["rls_caller"] = _caller_frame()
            if rls_org_id is not None:
                await clear_bypass_and_set_org(session, rls_org_id)
            elif system is not None:
                await bind_named_system(session, system)
            else:
                info["rls_bind"] = "tripwire"
                await session.execute(
                    text(
                        "SELECT set_config('app.current_org_id', '', true), set_config('app.bypass_rls', 'off', true)"
                    )
                )
                logger.warning("rls.tripwire path=get_db_context caller=%s", info["rls_caller"])
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def set_rls_org(session: AsyncSession, org_id: uuid.UUID | str) -> None:
    await clear_bypass_and_set_org(session, org_id)


async def set_rls_rollup(session: AsyncSession, org_id: uuid.UUID | str) -> None:
    await session.execute(
        text("SELECT set_config('app.rollup_org_id', :oid, true)"), {"oid": str(org_id)}
    )


async def bind_named_system(session: AsyncSession, name: str) -> None:
    require_system_path(name)
    info = _sync_info(session)
    info["rls_bind"] = "system"
    info[_SYSTEM_BIND_KEY] = name
    info.setdefault("rls_caller", _caller_frame())
    await session.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
    info["rls_txn_bound"] = True
    logger.info("rls.system_bind name=%s caller=%s", name, info.get("rls_caller"))


async def clear_rls_bypass(session: AsyncSession) -> None:
    info = _sync_info(session)
    info.pop(_SYSTEM_BIND_KEY, None)
    info.pop("rls_bind", None)
    await session.execute(text("SELECT set_config('app.bypass_rls', 'off', true)"))


async def clear_bypass_and_set_org(session: AsyncSession, org_id: uuid.UUID | str) -> None:
    info = _sync_info(session)
    info.pop(_SYSTEM_BIND_KEY, None)
    info["rls_bind"] = "org"
    info["rls_org_id"] = str(org_id)
    await session.execute(
        text(
            "SELECT set_config('app.bypass_rls', 'off', true), set_config('app.current_org_id', :oid, true)"
        ),
        {"oid": str(org_id)},
    )
    info["rls_txn_bound"] = True


async def run_worker_rls_probe() -> dict:
    factory = get_async_session_factory()
    async with factory() as raw:
        flags = (
            await raw.execute(
                text("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = current_user")
            )
        ).scalar()
        raw_count = int(
            (await raw.execute(text("SELECT count(*) FROM crm.organizations"))).scalar() or 0
        )
        await raw.commit()
    async with get_db_context(system="worker.rls_probe") as bypassed:
        bypass_count = int(
            (await bypassed.execute(text("SELECT count(*) FROM crm.organizations"))).scalar() or 0
        )
    if bypass_count == 0:
        logger.error("rls.probe.zero_match raw=%s bypass=%s", raw_count, bypass_count)
        raise RuntimeError(f"rls.probe.zero_match raw={raw_count} bypass={bypass_count}")
    if flags:
        logger.warning("rls.dormant raw=%s bypass=%s", raw_count, bypass_count)
        return {"status": "rls.dormant", "raw": raw_count, "bypass": bypass_count}
    logger.info("rls.probe.ok raw=%s bypass=%s", raw_count, bypass_count)
    return {"status": "ok", "raw": raw_count, "bypass": bypass_count}


async def close_db() -> None:
    global _async_engine, _async_session_factory, _engine_pid
    if _async_engine is not None:
        await _async_engine.dispose()
    _async_engine = None
    _async_session_factory = None
    _engine_pid = None
