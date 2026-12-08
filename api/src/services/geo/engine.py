from __future__ import annotations
import logging
from typing import Any
import httpx

logger = logging.getLogger(__name__)
_TEST_TRANSPORT: httpx.MockTransport | None = None
TAVILY_URL = "https://api.tavily.com/search"


class GeoEngineError(Exception):
    pass


async def tavily_answer(query: str, api_key: str, timeout: float = 45.0) -> dict[str, Any]:
    body = {
        "api_key": api_key,
        "query": query,
        "search_depth": "advanced",
        "include_answer": "advanced",
        "max_results": 8,
    }
    async with httpx.AsyncClient(timeout=timeout, transport=_TEST_TRANSPORT) as cx:
        resp = await cx.post(TAVILY_URL, json=body)
    if resp.status_code != 200:
        raise GeoEngineError(f"engine.provider_error status={resp.status_code}")
    data = resp.json()
    answer = data.get("answer") or ""
    links = [r.get("url", "") for r in data.get("results", []) if r.get("url")]
    return {"answer": answer, "links": links}


def parse_captures(records: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    captured: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in records or []:
        engine = str(rec.get("engine", "")).strip().lower()
        query = str(rec.get("query", "")).strip().lower()
        if not engine or not query:
            continue
        captured[engine, query] = {
            "answer": rec.get("answer", "") or "",
            "links": rec.get("links", []) or [],
        }
    return captured
