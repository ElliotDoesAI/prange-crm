from __future__ import annotations
import logging
from typing import NoReturn
from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)
RETIRED_DETAIL = "this endpoint has been retired"


def refuse_retired(request: Request) -> NoReturn:
    logger.info('route.retired_call path=%s method=%s', request.url.path, request.method)
    raise HTTPException(status_code=410, detail=RETIRED_DETAIL)
