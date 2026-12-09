"""Phạm vi APPROVER_QUEUE (thuần): cột `pending_approvers` của Vita Approval Request.

Cột là Small Text dạng `,user1,user2,` (có dấu phẩy ở hai đầu) để lọc bằng `like '%,user,%'` mà
không nhầm tiền tố (`a@x` khác `aa@x`). Rỗng khi phiếu đã đóng. Hàm ở đây chỉ xử lý chuỗi; dịch
vụ duyệt tính tập người chờ duyệt và ghi cột, còn hook quyền (frappe_api) đọc cột để quyết định.
"""

from __future__ import annotations

from collections.abc import Iterable

SEPARATOR = ","


def format_pending(users: Iterable[str]) -> str:
    """Tập user -> `,a,b,` (đã sắp xếp, bỏ trống/trùng). User có dấu phẩy bị bỏ (không hợp lệ)."""
    clean = sorted({u for u in users if u and SEPARATOR not in u})
    return f"{SEPARATOR}{SEPARATOR.join(clean)}{SEPARATOR}" if clean else ""


def parse_pending(text: str | None) -> frozenset[str]:
    return frozenset(p for p in (text or "").split(SEPARATOR) if p)


def like_pattern(user: str) -> str:
    """Mẫu LIKE khớp đúng một user trong cột (đã thoát `%`, `_` và `\\` trong user id).

    Dùng với `frappe.db.escape(...)` hoặc điều kiện `["like", mẫu]`: MariaDB mặc định dùng `\\`
    làm ký tự thoát của LIKE.
    """
    escaped = user.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{SEPARATOR}{escaped}{SEPARATOR}%"
