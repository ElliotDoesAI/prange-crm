from __future__ import annotations
from collections.abc import Iterator
from contextlib import contextmanager
from typing import NoReturn
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.dependencies import OrgContext
from src.core.scope import Scope
from src.services import actor as actor_service
from src.services._errors import (
    ApplicationError,
    BadGateway,
    BadRequest,
    Conflict,
    Forbidden,
    InvalidInput,
    Locked,
    NotFound,
    PayloadTooLarge,
    ServiceUnavailable,
    Unauthorized,
    UnsupportedMedia,
)

STATUS_BY_ERROR: dict[type[ApplicationError], int] = {
    BadRequest: 400,
    Unauthorized: 401,
    Forbidden: 403,
    NotFound: 404,
    Conflict: 409,
    PayloadTooLarge: 413,
    UnsupportedMedia: 415,
    InvalidInput: 422,
    Locked: 423,
    BadGateway: 502,
    ServiceUnavailable: 503,
}


def bind_scope(db: AsyncSession, org: OrgContext, *, actor_override: str | None = None) -> Scope:
    actor = actor_service.request_actor(org.user.user_id, actor_override)
    return Scope.bind(db, org, actor=actor)


def raise_http(error: ApplicationError) -> NoReturn:
    raise HTTPException(
        status_code=STATUS_BY_ERROR.get(type(error), 500), detail=error.detail
    ) from error


@contextmanager
def http_errors() -> Iterator[None]:
    try:
        yield
    except ApplicationError as error:
        raise_http(error)
