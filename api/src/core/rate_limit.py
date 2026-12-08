from __future__ import annotations
import logging
from ipaddress import ip_address
from src.core.config import settings

logger = logging.getLogger(__name__)
_cached_client = None


def _client(redis_url: str):
    global _cached_client
    if _cached_client is None:
        from redis.asyncio import from_url

        _cached_client = from_url(redis_url, decode_responses=True)
    return _cached_client


async def check_rate_limit(
    key: str, *, limit: int, window_seconds: int, redis_url: str
) -> tuple[bool, int]:
    if not redis_url:
        return False, window_seconds
    try:
        client = _client(redis_url)
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
        if count > limit:
            ttl = await client.ttl(key)
            return False, ttl if ttl > 0 else window_seconds
        return True, 0
    except Exception as exc:
        logger.warning("rate_limit.unavailable error=%s", type(exc).__name__)
        return False, window_seconds


def client_ip(peer: str | None, forwarded_for: str | None) -> str:
    peer = (peer or "").strip() or "unknown"
    try:
        address = ip_address(peer)
        for hop in reversed((forwarded_for or "").split(",")):
            if not any(address in network for network in settings.trusted_proxies):
                break
            address = ip_address(hop.strip())
        return str(address)
    except ValueError:
        return peer


def reset_client() -> None:
    global _cached_client
    _cached_client = None
