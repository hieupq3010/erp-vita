# ruff: noqa: E501
"""Hồ sơ nhân viên: chuẩn hóa/kiểm tra thông tin admin sửa, chọn vị trí. Hàm thuần."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError

_PHONE = re.compile(r"^\+?[0-9][0-9 .\-]{7,14}$")
MAX_NAME = 140


@dataclass(frozen=True)
class ProfileEdit:
    employee_name: str
    designation: str
    cell_number: str


def clean_edit(employee_name: str, designation: str, cell_number: str) -> ProfileEdit:
    """Họ tên bắt buộc (gọn khoảng trắng), chức danh bắt buộc, SĐT để trống hoặc 8-15 chữ số."""
    name = " ".join(employee_name.split())
    if not name:
        raise InvalidArgumentError("Họ tên không được để trống.")
    if len(name) > MAX_NAME:
        raise InvalidArgumentError(f"Họ tên tối đa {MAX_NAME} ký tự.")
    if not designation.strip():
        raise InvalidArgumentError("Chức danh không được để trống.")
    phone = cell_number.strip()
    if phone and not _PHONE.match(phone):
        raise InvalidArgumentError("Số điện thoại không hợp lệ.")
    return ProfileEdit(name, designation.strip(), phone)


def changed_fields(old: dict[str, str], new: ProfileEdit) -> dict[str, tuple[str, str]]:
    """Trường nào đổi (cũ, mới) để ghi audit; không đổi thì không ghi."""
    out: dict[str, tuple[str, str]] = {}
    for k, v in (
        ("employee_name", new.employee_name),
        ("designation", new.designation),
        ("cell_number", new.cell_number),
    ):
        if (old.get(k) or "") != v:
            out[k] = (old.get(k) or "", v)
    return out


def position_options(
    primary: str, extras: Iterable[str], selected: str | None
) -> list[dict[str, object]]:
    """Danh sách vị trí để chọn: chính trước, rồi các vị trí thêm; đánh dấu đang dùng. selected=None là dùng hợp tất cả."""
    seen: list[str] = []
    for p in [primary, *extras]:
        if p and p not in seen:
            seen.append(p)
    return [{"designation": p, "primary": p == primary, "active": p == selected} for p in seen]
