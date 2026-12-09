"""Liên kết lỏng (doctype, name) tới CRM/Hợp đồng/Thầu: không import module khác."""

from __future__ import annotations

from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError

# doctype được phép liên kết (khai báo tên, không nhập module). Chuỗi lạ bị từ chối.
ALLOWED_LINK_DOCTYPES: frozenset[str] = frozenset(
    (
        "Vita Deal",
        "Vita Lead",
        "Vita Contract",
        "Vita Tender",
        "Vita Tender Package",
        "Vita Meeting",
        "Vita Project",
    )
)


@dataclass(frozen=True)
class LooseRef:
    doctype: str
    name: str


def parse_link(doctype: str, name: str) -> LooseRef | None:
    """Cả hai rỗng -> không liên kết. Một trong hai rỗng hoặc doctype lạ -> lỗi."""
    dt, nm = doctype.strip(), name.strip()
    if not dt and not nm:
        return None
    if not dt or not nm:
        raise InvalidArgumentError("Liên kết cần cả loại chứng từ và mã.")
    if dt not in ALLOWED_LINK_DOCTYPES:
        raise InvalidArgumentError(f"Không liên kết được tới {dt}.")
    if len(nm) > 140:
        raise InvalidArgumentError("Mã chứng từ quá dài.")
    return LooseRef(dt, nm)
