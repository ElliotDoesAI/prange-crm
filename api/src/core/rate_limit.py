from __future__ import annotations
import logging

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
    try:
        client = _client(redis_url)
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
            return (True, 0)
        if count > limit:
            ttl = await client.ttl(key)
            return (False, max(int(ttl), 1) if ttl and ttl > 0 else window_seconds)
        return (True, 0)
    except Exception as exc:
        logger.warning("rate_limit.fail_open key=%s %s", key, str(exc)[:200])
        return (True, 0)


def client_ip(peer: str | None, forwarded_for: str | None) -> str:
    import ipaddress

    peer = (peer or "").strip() or "unknown"
    try:
        peer_private = (
            ipaddress.ip_address(peer).is_private or ipaddress.ip_address(peer).is_loopback
        )
    except ValueError:
        peer_private = False
    if peer_private and forwarded_for:
        last = forwarded_for.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(last))
        except ValueError:
            return peer
    return peer


def reset_client() -> None:
    global _cached_client
    _cached_client = None
