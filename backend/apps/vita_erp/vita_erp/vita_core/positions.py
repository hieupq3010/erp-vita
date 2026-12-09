"""Vị trí (Designation) đang hoạt động của một người dùng. Hàm thuần, không I/O.

Quy tắc 02: nhiều vị trí thì hợp quyền. "Chuyển vị trí" chỉ THU HẸP về một vị trí người đó đang giữ;
không bao giờ mở rộng quá tập vị trí được gán, nên không thể tự nâng quyền.
"""

from __future__ import annotations

from collections.abc import Iterable


def held_positions(primary: str | None, extras: Iterable[str]) -> frozenset[str]:
    """Tập vị trí được gán: chức danh chính trên hồ sơ nhân viên + các vị trí bổ nhiệm thêm."""
    out = {p for p in extras if p}
    if primary:
        out.add(primary)
    return frozenset(out)


def effective_positions(held: frozenset[str], selected: str | None) -> frozenset[str]:
    """Vị trí dùng để tính quyền; không chọn (hoặc chọn lậu) thì hợp tất cả vị trí."""
    if selected and selected in held:
        return frozenset({selected})
    return held
