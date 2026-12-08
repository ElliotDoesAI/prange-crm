from __future__ import annotations
import math
from typing import Any

_EARTH_R_M = 6378137.0
_SQM_TO_SQFT = 10.7639104167
_SQFT_PER_ACRE = 43560.0
_M_TO_FT = 3.280839895


def _vertex(point: Any) -> tuple[float, float] | None:
    lat: Any
    lng: Any
    if isinstance(point, dict):
        lat = point.get("lat")
        lng = point.get("lng")
        if lng is None:
            lng = point.get("lon")
    elif isinstance(point, (list, tuple)) and len(point) >= 2:
        lat, lng = (point[0], point[1])
    else:
        return None
    try:
        flat, flng = (float(lat), float(lng))
    except (TypeError, ValueError):
        return None
    if not (-90.0 <= flat <= 90.0 and -180.0 <= flng <= 180.0):
        return None
    return (flat, flng)


def normalize_ring(points: Any) -> list[tuple[float, float]]:
    ring: list[tuple[float, float]] = []
    for p in points or []:
        v = _vertex(p)
        if v is not None:
            ring.append(v)
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    return ring


def _project(lat: float, lng: float, lat0_rad: float) -> tuple[float, float]:
    x = math.radians(lng) * _EARTH_R_M * math.cos(lat0_rad)
    y = math.radians(lat) * _EARTH_R_M
    return (x, y)


def polygon_area_sqm(points: Any) -> float:
    ring = normalize_ring(points)
    n = len(ring)
    if n < 3:
        return 0.0
    lat0_rad = math.radians(sum((lat for lat, _ in ring)) / n)
    proj = [_project(lat, lng, lat0_rad) for lat, lng in ring]
    cross = 0.0
    for i in range(n):
        x1, y1 = proj[i]
        x2, y2 = proj[(i + 1) % n]
        cross += x1 * y2 - x2 * y1
    return abs(cross) / 2.0


def polygon_area_sqft(points: Any) -> int:
    return int(round(polygon_area_sqm(points) * _SQM_TO_SQFT))


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1 = a
    lat2, lng2 = b
    p1, p2 = (math.radians(lat1), math.radians(lat2))
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * _EARTH_R_M * math.asin(min(1.0, math.sqrt(h)))


def polygon_perimeter_ft(points: Any) -> int:
    ring = normalize_ring(points)
    n = len(ring)
    if n < 2:
        return 0
    meters = sum((_haversine_m(ring[i], ring[(i + 1) % n]) for i in range(n)))
    return int(round(meters * _M_TO_FT))


def measure_polygon(points: Any) -> dict[str, Any]:
    ring = normalize_ring(points)
    sqm = polygon_area_sqm(ring)
    sqft = int(round(sqm * _SQM_TO_SQFT))
    return {
        "sqft": sqft,
        "sqm": round(sqm, 2),
        "acres": round(sqft / _SQFT_PER_ACRE, 4) if sqft else 0.0,
        "perimeter_ft": polygon_perimeter_ft(ring),
        "vertices": len(ring),
        "method": "equirectangular_shoelace",
    }
