from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ClientParams:
    brand: str
    niche: str = "field service"
    state: str = ""
    domain: str = ""
    aliases: list[str] = field(default_factory=list)
    cities: list[str] = field(default_factory=list)
    services: list[str] = field(default_factory=list)
    competitors: list[str] = field(default_factory=list)
    max_city_prompts: int = 6
    max_service_city_prompts: int = 12


def build_prompts(p: ClientParams) -> list[dict[str, str]]:
    prompts: list[dict[str, str]] = []
    st = f", {p.state}" if p.state else ""
    city_templates = [
        "best {niche} company in {city}{st}",
        "who is the best {niche} service in {city}{st}",
        "top rated {niche} companies in {city}{st}",
        "recommend a {niche} company in {city}{st}",
    ]
    svc_templates = ["who does {service} in {city}{st}", "best company for {service} in {city}{st}"]
    cities = p.cities or [""]
    n_city = 0
    for city in cities:
        for t in city_templates:
            if n_city >= p.max_city_prompts:
                break
            prompts.append(
                {
                    "query": t.format(niche=p.niche, city=city, st=st).strip(),
                    "city": city,
                    "service": "",
                    "kind": "city",
                }
            )
            n_city += 1
    n_sc = 0
    for city in cities:
        for service in p.services:
            for t in svc_templates:
                if n_sc >= p.max_service_city_prompts:
                    break
                prompts.append(
                    {
                        "query": t.format(service=service, city=city, st=st).strip(),
                        "city": city,
                        "service": service,
                        "kind": "service_city",
                    }
                )
                n_sc += 1
    return prompts


def _name_in(text: str, name: str) -> bool:
    if not name:
        return False
    return re.search("\\b" + re.escape(name) + "\\b", text, re.IGNORECASE) is not None


def _first_pos(text: str, name: str) -> int | None:
    if not name:
        return None
    m = re.search("\\b" + re.escape(name) + "\\b", text, re.IGNORECASE)
    return m.start() if m else None


def score_answer(p: ClientParams, answer: str, links: list[str]) -> dict[str, Any]:
    text = answer or ""
    brand_names = [p.brand] + list(p.aliases)
    brand_appeared = any((_name_in(text, n) for n in brand_names))
    brand_offsets = [o for o in (_first_pos(text, n) for n in brand_names) if o is not None]
    brand_offset = min(brand_offsets) if brand_offsets else None
    competitors_named = [c for c in p.competitors if _name_in(text, c)]
    comp_offsets = {c: _first_pos(text, c) for c in competitors_named}
    ordered = sorted(
        ([("__brand__", brand_offset)] if brand_offset is not None else [])
        + [(c, o) for c, o in comp_offsets.items() if o is not None],
        key=lambda kv: kv[1],
    )
    position = next((i + 1 for i, (k, _) in enumerate(ordered) if k == "__brand__"), None)
    citation_present = False
    if p.domain:
        dom = p.domain.lower().replace("www.", "")
        citation_present = any((dom in (link or "").lower() for link in links))
    brand_cnt = 1 if brand_appeared else 0
    denom = brand_cnt + len(competitors_named)
    sov = brand_cnt / denom if denom else 0.0
    return {
        "brand_appeared": brand_appeared,
        "position": position,
        "citation_present": citation_present,
        "competitors_named": competitors_named,
        "sov": round(sov, 3),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    per_engine: dict[str, dict[str, Any]] = {}
    for r in rows:
        e = r["engine"]
        d = per_engine.setdefault(
            e,
            {"n": 0, "appeared": 0, "cited": 0, "sov_sum": 0.0, "positions": [], "competitors": {}},
        )
        d["n"] += 1
        d["appeared"] += 1 if r["brand_appeared"] else 0
        d["cited"] += 1 if r["citation_present"] else 0
        d["sov_sum"] += r["sov"]
        if r["position"]:
            d["positions"].append(r["position"])
        for c in r["competitors_named"]:
            d["competitors"][c] = d["competitors"].get(c, 0) + 1
    out: dict[str, dict[str, Any]] = {}
    for e, d in per_engine.items():
        n = d["n"]
        positions = d["positions"]
        out[e] = {
            "queries": n,
            "presence_rate": round(d["appeared"] / n, 3) if n else 0.0,
            "citation_rate": round(d["cited"] / n, 3) if n else 0.0,
            "avg_sov": round(d["sov_sum"] / n, 3) if n else 0.0,
            "avg_position": round(sum(positions) / len(positions), 2) if positions else None,
            "top_competitors": sorted(d["competitors"].items(), key=lambda kv: -kv[1])[:5],
        }
    return out
