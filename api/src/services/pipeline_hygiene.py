from __future__ import annotations
import logging
import uuid
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
TARGET_STAGE = "not interested"
_TARGET_SQL = "'" + TARGET_STAGE.replace("'", "''") + "'"
