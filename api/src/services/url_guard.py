from __future__ import annotations
import asyncio
import ipaddress
import socket
import httpx


class UnsafeUrlError(Exception):
    pass


import os as _os

_EXTRA_DENY_CIDRS = [ipaddress.ip_network("100.64.0.0/10")]
for _c in (_os.environ.get("CRM_SSRF_EXTRA_DENY_CIDRS") or "").split(","):
    _c = _c.strip()
    if _c:
        try:
            _EXTRA_DENY_CIDRS.append(ipaddress.ip_network(_c, strict=False))
        except ValueError:
            pass


def _ip_is_blocked(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if any((ip in net for net in _EXTRA_DENY_CIDRS if ip.version == net.version)):
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv6Address) and ip.is_site_local)
    )


async def _public_address(url: httpx.URL) -> str:
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise UnsafeUrlError("invalid public URL")
    try:
        addresses = await asyncio.to_thread(
            socket.getaddrinfo, url.raw_host.decode("ascii"),
            url.port or (443 if url.scheme == "https" else 80), 0, socket.SOCK_STREAM,
        )
    except (OSError, ValueError) as exc:
        raise UnsafeUrlError("DNS resolution failed") from exc
    ips = [entry[4][0] for entry in addresses]
    if not ips or any(_ip_is_blocked(ip) for ip in ips):
        raise UnsafeUrlError("non-public address")
    return ips[0]


async def safe_request(method: str, url: str, *, headers=None, content=None, timeout=10.0,
                       max_redirects=3, max_bytes=2_000_000) -> httpx.Response:
    current = httpx.URL(url)
    for _ in range(max_redirects + 1):
        ip = await _public_address(current)
        # The TCP destination is numeric. HTTP and certificate verification use the original host.
        request_headers = httpx.Headers(headers)
        request_headers["Host"] = current.netloc.decode("ascii")
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            async with client.stream(method, current.copy_with(host=ip), headers=request_headers,
                                     content=content, extensions={"sni_hostname": current.raw_host.decode("ascii")}) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    target = current.join(resp.headers["location"])
                    if (method != "GET" or content is not None or
                            any(k.lower() != "user-agent" for k in (headers or {}))):
                        if (current.scheme, current.netloc) != (target.scheme, target.netloc):
                            raise UnsafeUrlError("cross-origin redirect refused")
                    current = target
                    continue
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    if len(body) + len(chunk) > max_bytes:
                        raise UnsafeUrlError("response too large")
                    body.extend(chunk)
                response_headers = dict(resp.headers)
                response_headers.pop("content-encoding", None)
                return httpx.Response(resp.status_code, headers=response_headers, content=bytes(body),
                                      request=httpx.Request(method, current))
    raise UnsafeUrlError("too many redirects")


async def safe_get(url: str, **options) -> httpx.Response:
    return await safe_request("GET", url, **options)
