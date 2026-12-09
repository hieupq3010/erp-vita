"""Kiểm bán kính chấm công offline bằng Haversine; không gọi dịch vụ geocoding ngoài."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class Geofence:
    name: str
    lat: float
    lng: float
    radius_m: float


@dataclass(frozen=True)
class GeoCheck:
    inside: bool
    nearest: str | None
    distance_m: float


def validate_coord(lat: float, lng: float) -> None:
    if not (math.isfinite(lat) and math.isfinite(lng)):
        raise ValueError("non-finite coordinate")
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError("coordinate out of range")


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def check_geofence(lat: float, lng: float, fences: Sequence[Geofence]) -> GeoCheck:
    validate_coord(lat, lng)
    best: tuple[float, Geofence] | None = None
    for f in fences:
        d = haversine_m(lat, lng, f.lat, f.lng)
        if best is None or d < best[0]:
            best = (d, f)
    if best is None:
        return GeoCheck(False, None, math.inf)
    d, f = best
    return GeoCheck(d <= f.radius_m, f.name, d)


def grid_key(lat: float, lng: float) -> tuple[int, int]:
    """Khoá cache lưới ~11m (4 chữ số thập phân) cho reverse-geocoding tuỳ chọn."""
    validate_coord(lat, lng)
    return (round(lat * 10_000), round(lng * 10_000))
