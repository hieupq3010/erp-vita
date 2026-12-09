# ruff: noqa: E501
"""Nhập lead từ nguồn cũ (Bitrix24, Odoo, CSV tự do): ánh xạ cột, kiểm hợp lệ, phát hiện trùng.

Hàm thuần, không I/O. Dry-run luôn là bước đầu: kết quả chỉ liệt kê, không ghi gì.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vita_erp.vita_core.errors import InvalidArgumentError

from . import lead as ld
from .party import canonical_phone

MAX_ROWS = 2000

# Tên cột nguồn (viết thường, bỏ khoảng trắng/gạch dưới) -> trường Vita Lead.
ALIASES: dict[str, str] = {
    "leadname": "lead_name",
    "name": "lead_name",
    "contactname": "lead_name",
    "title": "lead_name",
    "hovaten": "lead_name",
    "companyname": "company_name",
    "companytitle": "company_name",
    "partnername": "company_name",
    "company": "company_name",
    "congty": "company_name",
    "mobileno": "mobile_no",
    "phone": "mobile_no",
    "mobile": "mobile_no",
    "sodienthoai": "mobile_no",
    "emailid": "email_id",
    "email": "email_id",
    "city": "city",
    "tinh": "city",
    "source": "source",
    "sourceid": "source",
    "nguon": "source",
    "taxid": "tax_id",
    "masothue": "tax_id",
}


@dataclass(frozen=True)
class RowResult:
    line: int
    status: str  # OK | DUPLICATE | INVALID
    fields: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    reason: str = ""


@dataclass(frozen=True)
class ImportPlan:
    rows: tuple[RowResult, ...]

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)


def _key(col: str) -> str:
    return re.sub(r"[^a-z0-9]", "", col.lower())


def map_row(raw: Mapping[str, object]) -> dict[str, str]:
    """Đổi tên cột nguồn về trường Vita Lead; cột lạ bị bỏ, cột trùng đích giữ giá trị đầu tiên có chữ."""
    out: dict[str, str] = {}
    for col, val in raw.items():
        target = ALIASES.get(_key(str(col)))
        text = str(val or "").strip()
        if target and text and target not in out:
            out[target] = text
    return out


def plan_import(
    rows: Sequence[Mapping[str, object]], existing_phones: frozenset[str]
) -> ImportPlan:
    """Kiểm từng dòng: hợp lệ theo `validate_new_lead`, trùng SĐT với dữ liệu có sẵn hoặc trong file."""
    if len(rows) > MAX_ROWS:
        raise InvalidArgumentError(f"Tối đa {MAX_ROWS} dòng mỗi lần nhập")
    seen = set(existing_phones)
    out: list[RowResult] = []
    for i, raw in enumerate(rows, start=2):  # dòng 1 là tiêu đề
        mapped = map_row(raw)
        try:
            clean = ld.validate_new_lead(mapped)
        except InvalidArgumentError as e:
            out.append(RowResult(i, "INVALID", mapped, str(e)))
            continue
        phone = canonical_phone(clean.get("mobile_no", "")) if clean.get("mobile_no") else None
        if phone and phone in seen:
            out.append(RowResult(i, "DUPLICATE", clean, "Trùng số điện thoại"))
            continue
        if phone:
            seen.add(phone)
        out.append(RowResult(i, "OK", clean))
    return ImportPlan(tuple(out))
