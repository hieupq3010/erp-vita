"""Xoá mềm CRM (Lead/Deal): hàm thuần, không I/O. Lý do bắt buộc; Deal đã Thắng không xoá được."""

from __future__ import annotations

from vita_erp.vita_core.errors import InvalidArgumentError

MIN_REASON = 3
MAX_REASON = 200
TRASH_KINDS = ("all", "deal", "lead")


def clean_reason(reason: str) -> str:
    text = " ".join((reason or "").split())[:MAX_REASON]
    if len(text) < MIN_REASON:
        raise InvalidArgumentError("Cần nhập lý do xoá (tối thiểu 3 ký tự)")
    return text


def check_deal_deletable(status: str) -> None:
    """Deal đã thắng gắn với đơn/hợp đồng: không cho xoá, chỉ chuyển trạng thái."""
    if status == "Won":
        raise InvalidArgumentError("Deal đã thắng không thể xoá")


def normalize_kind(kind: str) -> str:
    return kind if kind in TRASH_KINDS else "all"


def is_live(row: dict[str, object]) -> bool:
    return not bool(row.get("is_deleted"))
