"""Nghỉ phép: đếm ngày + chuỗi duyệt (port từ nvm_web.nghi_phep; bỏ luật 7 ngày đã lỗi thời).

Chuỗi duyệt là CẤU HÌNH (không hard-code email): truyền maps vào `resolve_chain`.
Bước: "TRUONG" (trưởng nhóm), "HR", "TGD" (luôn có mặt cuối chuỗi), hoặc mã người cụ thể.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

LEAVE_TYPES = ("Phép năm", "Việc riêng có lương", "Không hưởng lương", "Ốm đau", "Thai sản", "Khác")
MAX_TRIP_DAYS = 62
MAX_STEPS = 3
DEFAULT_CHAIN: tuple[str, ...] = ("TRUONG", "HR", "TGD")


def leave_days(start: date, end: date, from_half: bool = False, to_half: bool = False) -> Decimal:
    """Đếm ngày làm việc (T2-T6); nửa ngày ở đầu/cuối trừ 0.5 mỗi đầu."""
    if end < start:
        raise ValueError("end before start")
    n = Decimal(0)
    d = start
    while d <= end:
        if d.weekday() < 5:
            n += Decimal(1)
            if d == start and from_half:
                n -= Decimal("0.5")
            if d == end and to_half and not (d == start and from_half):
                n -= Decimal("0.5")
        d += timedelta(days=1)
    return n


def validate_trip(start: date, end: date) -> None:
    if end < start:
        raise ValueError("end before start")
    if (end - start).days + 1 > MAX_TRIP_DAYS:
        raise ValueError(f"trip longer than {MAX_TRIP_DAYS} days")


@dataclass(frozen=True)
class ChainConfig:
    by_person: Mapping[str, Sequence[str]]
    by_profile: Mapping[str, Sequence[str]]
    by_group: Mapping[str, Sequence[str]]
    default: Sequence[str] | None = None  # chuỗi mặc định từ cấu hình; None -> DEFAULT_CHAIN


def normalize_chain(steps: Sequence[str], requester: str) -> tuple[str, ...]:
    """Bỏ trùng + bỏ chính người đề nghị; TGD luôn ở cuối; tối đa 3 bước; rỗng -> [TGD]."""
    seen: list[str] = []
    for s in steps:
        if s != requester and s != "TGD" and s not in seen:
            seen.append(s)
    seen = seen[: MAX_STEPS - 1]
    return (*seen, "TGD")


def resolve_chain(requester: str, profile: str, group: str, cfg: ChainConfig) -> tuple[str, ...]:
    """Ưu tiên: người > hồ sơ > nhóm > mặc định."""
    for table, key in (
        (cfg.by_person, requester),
        (cfg.by_profile, profile),
        (cfg.by_group, group),
    ):
        if key in table:
            return normalize_chain(table[key], requester)
    return normalize_chain(cfg.default or DEFAULT_CHAIN, requester)
