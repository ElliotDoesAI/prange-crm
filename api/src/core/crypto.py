from __future__ import annotations
import logging
from typing import Any
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text, text
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.types import TypeDecorator
from src.core.config import settings

logger = logging.getLogger(__name__)
SEAL_PREFIX = "v1:"
LEGACY_UNSEAL_EVENT = "mailbox_token.legacy_plaintext"
_legacy_unseal_count = 0


class SecretsUnavailable(RuntimeError):
    pass


def legacy_unseal_count() -> int:
    return _legacy_unseal_count


def reset_legacy_unseal_count() -> None:
    global _legacy_unseal_count
    _legacy_unseal_count = 0


def is_sealed(value: str | None) -> bool:
    return bool(value) and str(value).startswith(SEAL_PREFIX)


def _fernet_keys() -> list[bytes]:
    raw = getattr(settings, "secrets_encryption_keys", None) or ""
    keys: list[bytes] = []
    for part in str(raw).split(","):
        item = part.strip()
        if not item or item.lower().startswith("changeme"):
            continue
        blob = item.encode("ascii")
        try:
            Fernet(blob)
        except (ValueError, TypeError):
            continue
        keys.append(blob)
    return keys


def _multi() -> MultiFernet:
    keys = _fernet_keys()
    if not keys:
        raise SecretsUnavailable("SECRETS_ENCRYPTION_KEYS has no usable Fernet key")
    return MultiFernet([Fernet(k) for k in keys])


def assert_secrets_encryption_ready() -> None:
    env = getattr(settings, "environment", None) or settings.app_env
    if env != "production":
        return
    if not _fernet_keys():
        raise SecretsUnavailable(
            "SECRETS_ENCRYPTION_KEYS is required when settings.environment is production"
        )


def assert_jwt_ready() -> None:
    secret = str(getattr(settings, "supabase_jwt_secret", "") or "").strip()
    if len(secret) < 32 or secret.lower().startswith("changeme"):
        raise SecretsUnavailable(
            "SUPABASE_JWT_SECRET is empty or a known placeholder; refusing to start"
        )


def seal(value: str | None) -> str | None:
    if value is None:
        return None
    if is_sealed(value):
        return value
    token = _multi().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{SEAL_PREFIX}{token}"


def unseal(value: str | None) -> str | None:
    global _legacy_unseal_count
    if value is None:
        return None
    if not is_sealed(value):
        _legacy_unseal_count += 1
        logger.info(LEGACY_UNSEAL_EVENT)
        return value
    token = value[len(SEAL_PREFIX) :].encode("ascii")
    try:
        return _multi().decrypt(token).decode("utf-8")
    except (SecretsUnavailable, InvalidToken, ValueError) as exc:
        raise SecretsUnavailable("unable to unseal mailbox token") from exc


class EncryptedSecret(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return seal(str(value))

    def process_result_value(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return unseal(str(value))


async def reseal_legacy_token(db: Any, acct: Any, column: str) -> bool:
    table = acct.__table__
    raw = (
        await db.execute(
            text(f"SELECT {column} FROM {table.schema}.{table.name} WHERE id = :id"),
            {"id": acct.id},
        )
    ).scalar_one_or_none()
    if raw and (not is_sealed(raw)):
        flag_modified(acct, column)
        await db.flush()
        return True
    return False


async def reseal_legacy_mailbox_tokens(db: Any, acct: Any) -> bool:
    return await reseal_legacy_token(db, acct, "google_refresh_token")
