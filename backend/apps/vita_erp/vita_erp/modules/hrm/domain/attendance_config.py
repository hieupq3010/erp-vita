"""Cấu hình chấm công (thuần): kiểm đầu vào của màn cấu hình và quy tắc ngoài văn phòng."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

OUTSIDE_MODES = ("ALLOW", "FLAG", "BLOCK")
DEFAULT_OUTSIDE_MODE = "FLAG"  # hành vi cũ: ghi nhận kèm cờ ngoài vùng
DEFAULT_SHIFT_START = "08:00:00"
DEFAULT_SHIFT_END = "17:00:00"
MAX_RADIUS_M = 10_000.0
MIN_RADIUS_M = 10.0
_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")


@dataclass(frozen=True)
class AttendanceSettings:
    effective_date: str  # ISO yyyy-mm-dd hoặc rỗng
    shift_start: str  # HH:MM:SS
    shift_end: str
    outside_mode: str


@dataclass(frozen=True)
class FenceInput:
    geofence_name: str
    lat: float
    lng: float
    radius_m: float
    branch: str
    department: str


def clean_time(value: Any, default: str) -> str:
    text = str(value or "").strip()
    if not text:
        return default
    m = _HHMM.match(text)
    if m is None:
        raise ValueError("Giờ ca không hợp lệ (HH:MM).")
    return f"{int(m.group(1)):02d}:{m.group(2)}:{m.group(3) or '00'}"


def clean_settings(raw: Mapping[str, Any]) -> AttendanceSettings:
    eff = str(raw.get("effective_date") or "").strip()
    if eff:
        try:
            eff = date.fromisoformat(eff[:10]).isoformat()
        except ValueError as e:
            raise ValueError("Ngày áp dụng không hợp lệ.") from e
    start = clean_time(raw.get("shift_start"), DEFAULT_SHIFT_START)
    end = clean_time(raw.get("shift_end"), DEFAULT_SHIFT_END)
    if end <= start:
        raise ValueError("Giờ kết thúc ca phải sau giờ bắt đầu.")
    mode = str(raw.get("outside_mode") or DEFAULT_OUTSIDE_MODE).strip().upper()
    if mode not in OUTSIDE_MODES:
        raise ValueError("Chế độ ngoài văn phòng không hợp lệ.")
    return AttendanceSettings(eff, start, end, mode)


def clean_fence(raw: Mapping[str, Any]) -> FenceInput:
    name = " ".join(str(raw.get("geofence_name") or "").split())
    if not name or len(name) > 140:
        raise ValueError("Tên văn phòng bắt buộc (tối đa 140 ký tự).")
    try:
        lat, lng, rad = float(raw["lat"]), float(raw["lng"]), float(raw["radius_m"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError("Tọa độ và bán kính phải là số.") from e
    if not all(math.isfinite(x) for x in (lat, lng, rad)):
        raise ValueError("Tọa độ và bán kính phải là số hữu hạn.")
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError("Tọa độ ngoài phạm vi.")
    if not MIN_RADIUS_M <= rad <= MAX_RADIUS_M:
        raise ValueError(f"Bán kính phải từ {MIN_RADIUS_M:g} đến {MAX_RADIUS_M:g} m.")
    return FenceInput(
        name,
        lat,
        lng,
        rad,
        str(raw.get("branch") or "").strip(),
        str(raw.get("department") or "").strip(),
    )


def outside_blocks(mode: str, inside: bool, has_fences: bool) -> bool:
    """Chỉ chặn khi chế độ BLOCK, có hàng rào áp dụng và vị trí nằm ngoài tất cả."""
    return mode == "BLOCK" and has_fences and not inside
