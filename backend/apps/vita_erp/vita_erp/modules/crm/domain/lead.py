# ruff: noqa: E501
"""Lead: trạng thái (ERPNext chuẩn), guard chuyển trạng thái, chấm điểm, nguồn, bộ lọc."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError, VitaError

from .party import canonical_phone, normalize_name, tax_key

LEAD_STATUSES: tuple[str, ...] = (
    "Lead", "Open", "Replied", "Opportunity", "Quotation",
    "Interested", "Lost Quotation", "Do Not Contact", "Converted",
)  # fmt: skip
CONVERTED = "Converted"
# "Đang mở" = không thuộc ba trạng thái này.
CLOSED_STATUSES: frozenset[str] = frozenset({CONVERTED, "Do Not Contact", "Lost Quotation"})
LEAD_FIELDS: frozenset[str] = frozenset(
    {"lead_name", "company_name", "mobile_no", "email_id", "city", "source"}
)
LEAD_SOURCES: Mapping[str, int] = {
    "Giới thiệu": 25, "Khách tự đến": 20, "Webchat": 15, "Facebook Ads": 12, "Zalo": 12,
    "Hội thảo": 15, "Bitrix": 8, "Cold call": 5, "Khác": 3,
}  # fmt: skip
FILTERS: tuple[str, ...] = ("tat_ca", "dang_mo", "cua_toi")


class LeadTransitionError(VitaError):
    code = "ERR_CRM_LEAD_TRANSITION"
    http_status = 409


def is_open(status: str) -> bool:
    return status not in CLOSED_STATUSES


def check_lead_transition(current: str, new: str, *, via_convert: bool = False) -> None:
    """Guard duy nhất của manifest: vào Converted chỉ qua chuyển đổi; Converted là trạng thái cuối.

    Các trạng thái còn lại đổi tự do (nhưng phải thuộc danh sách).
    """
    if current not in LEAD_STATUSES:
        raise InvalidArgumentError(f"Trạng thái lead không hợp lệ: {current}")
    if new not in LEAD_STATUSES:
        raise InvalidArgumentError(f"Trạng thái lead không hợp lệ: {new}")
    if current == CONVERTED:
        raise LeadTransitionError("Lead đã chuyển đổi, không đổi trạng thái được.")
    if new == CONVERTED and not via_convert:
        raise LeadTransitionError("Chỉ chuyển lead sang Converted bằng chức năng chuyển đổi.")


def validate_new_lead(fields: Mapping[str, str]) -> dict[str, str]:
    """Chỉ nhận trường cho phép; thiếu cả tên người lẫn đơn vị -> lỗi."""
    clean = {k: v.strip() for k, v in fields.items() if k in LEAD_FIELDS and v.strip()}
    if not clean.get("lead_name") and not clean.get("company_name"):
        raise InvalidArgumentError("Cần nhập tên người liên hệ hoặc tên đơn vị")
    mobile = clean.get("mobile_no")
    if mobile and canonical_phone(mobile) is None:
        raise InvalidArgumentError("Số điện thoại không hợp lệ")
    return clean


@dataclass(frozen=True)
class LeadScoreInput:
    source: str = ""
    mobile_no: str = ""
    email_id: str = ""
    company_name: str = ""
    lead_name: str = ""
    city: str = ""
    tax_id: str = ""
    has_interest: bool = False  # đã có yêu cầu/quan tâm cụ thể


def score_lead(i: LeadScoreInput) -> int:
    """Điểm 0-100: nguồn (tối đa 25) + độ đầy đủ liên hệ + dấu hiệu quan tâm. Tất định, số nguyên."""
    score = LEAD_SOURCES.get(i.source, 0)
    if canonical_phone(i.mobile_no) is not None:
        score += 20
    if "@" in i.email_id and "." in i.email_id.rsplit("@", 1)[-1]:
        score += 15
    if normalize_name(i.company_name):
        score += 15
    if i.lead_name.strip():
        score += 5
    if i.city.strip():
        score += 5
    if tax_key(i.tax_id):
        score += 5
    if i.has_interest:
        score += 10
    return min(score, 100)


def score_band(score: int) -> str:
    if score >= 70:
        return "HOT"
    if score >= 40:
        return "WARM"
    return "COLD"


def matches_filter(kind: str, status: str, lead_owner: str, user: str) -> bool:
    if kind == "tat_ca":
        return True
    if kind == "dang_mo":
        return is_open(status)
    if kind == "cua_toi":
        return is_open(status) and lead_owner == user
    raise InvalidArgumentError(f"Bộ lọc không hợp lệ: {kind}")


def escape_like(term: str) -> str:
    """Escape backslash, % và _ cho LIKE; cắt 100 ký tự."""
    t = term.strip()[:100]
    return t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
