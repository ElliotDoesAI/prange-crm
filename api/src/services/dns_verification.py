from __future__ import annotations
from hmac import compare_digest
from typing import Protocol, runtime_checkable


class ResolverError(Exception):
    pass


@runtime_checkable
class DnsResolver(Protocol):
    async def txt(self, name: str) -> list[str]:
        pass


def join_txt_rdata(parts: list[str] | tuple[str, ...] | str) -> str:
    chunks = [parts] if isinstance(parts, str) else list(parts)
    joined = "".join((str(part) for part in chunks))
    return joined.strip().strip('"').strip()


def verification_txt_value(token: str) -> str:
    return f"crm-site-verification={token}"


def txt_matches(records: list[str], token: str) -> bool:
    if not token:
        return False
    expected = verification_txt_value(token).encode()
    return any(compare_digest(join_txt_rdata(record).encode(), expected) for record in records)


class AiodnsResolver:
    def __init__(self) -> None:
        import aiodns

        self._resolver = aiodns.DNSResolver()

    async def txt(self, name: str) -> list[str]:
        import aiodns

        try:
            records = await self._resolver.query(name, "TXT")
        except aiodns.error.DNSError as exc:
            raise ResolverError(str(exc)) from exc
        out: list[str] = []
        for rec in records:
            text = getattr(rec, "text", rec)
            if isinstance(text, bytes):
                text = text.decode()
            if isinstance(text, (list, tuple)):
                pieces = [part.decode() if isinstance(part, bytes) else str(part) for part in text]
                out.append(join_txt_rdata(pieces))
            else:
                out.append(str(text))
        return out
