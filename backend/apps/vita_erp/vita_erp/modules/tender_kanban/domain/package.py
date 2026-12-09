"""Hồ sơ gói thầu: kiểm dữ liệu tạo/sửa, người phụ trách + quan sát (<=30), giao việc theo mẫu
giai đoạn (<=20 dòng, tiêu đề <=140). Hàm thuần, Decimal cho tiền."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from vita_erp.vita_core.errors import InvalidArgumentError

from . import kanban as kb

MAX_WATCHERS = 30
MAX_TASKS = 20
MAX_TITLE = 140
EDITABLE: tuple[str, ...] = (
    "tender_name", "customer", "notice_no", "bid_close", "bid_value", "guarantee_amount",
    "guarantee_bank", "guarantee_expiry", "competitor_prices", "result_note",
)  # fmt: skip
MONEY_FIELDS = frozenset({"bid_value", "guarantee_amount"})
DATE_FIELDS = frozenset({"bid_close", "guarantee_expiry"})

# Mẫu việc theo cột (giai đoạn): (tiêu đề, số ngày kể từ hôm nay)
TASK_TEMPLATES: dict[str, tuple[tuple[str, int], ...]] = {
    kb.C_NOTICE: (("Đọc kỹ hồ sơ mời thầu", 1), ("Họp quyết định tham gia thầu", 3)),
    kb.C_PREPARE: (
        ("Chuẩn bị hồ sơ năng lực", 5),
        ("Xin thư bảo lãnh dự thầu", 7),
        ("Lập bảng giá dự thầu", 9),
        ("Rà soát và ký hồ sơ", 11),
    ),
    kb.C_SUBMIT: (("Nộp hồ sơ dự thầu", 1), ("Theo dõi xác nhận đã nộp", 2)),
    kb.C_OPENING: (("Dự lễ mở thầu / ghi biên bản", 1), ("Theo dõi giá các nhà thầu khác", 2)),
    kb.C_RESULT: (("Theo dõi kết quả lựa chọn nhà thầu", 3),),
    kb.C_FINAL: (("Thương thảo và ký hợp đồng", 7), ("Tất toán bảo lãnh dự thầu", 14)),
}


def parse_money(v: Any, name: str) -> Decimal | None:
    if v in (None, ""):
        return None
    if isinstance(v, float) or isinstance(v, bool):
        v = str(v)
    try:
        d = Decimal(str(v).strip())
    except InvalidOperation:
        raise InvalidArgumentError(f"{name}: không phải số") from None
    if not d.is_finite() or d < 0:
        raise InvalidArgumentError(f"{name}: phải >= 0")
    return d


def parse_day(v: Any, name: str) -> date | None:
    if v in (None, ""):
        return None
    try:
        return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    except ValueError:
        raise InvalidArgumentError(f"{name}: ngày không hợp lệ") from None


def clean_fields(raw: Mapping[str, Any], *, creating: bool) -> dict[str, Any]:
    """Chỉ các trường trong EDITABLE; tiền -> Decimal (chuỗi khi ghi), ngày -> date."""
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if k not in EDITABLE:
            raise InvalidArgumentError(f"Trường không được sửa: {k}")
        if k in MONEY_FIELDS:
            out[k] = parse_money(v, k)
        elif k in DATE_FIELDS:
            out[k] = parse_day(v, k)
        else:
            out[k] = str(v or "").strip()
    if creating:
        if not out.get("tender_name"):
            raise InvalidArgumentError("Tên gói thầu bắt buộc.")
        if not out.get("customer"):
            raise InvalidArgumentError("Khách hàng (đơn vị mời thầu) bắt buộc.")
    if "tender_name" in out and len(out["tender_name"]) > MAX_TITLE:
        raise InvalidArgumentError(f"Tên gói thầu tối đa {MAX_TITLE} ký tự.")
    gb, gv = out.get("guarantee_amount"), out.get("bid_value")
    if gb is not None and gv is not None and gb > gv:
        raise InvalidArgumentError("Bảo lãnh dự thầu không được lớn hơn giá trị gói thầu.")
    return out


def clean_watchers(users: Iterable[str], exclude: Iterable[str] = ()) -> list[str]:
    """Bỏ trùng + bỏ người đã là phụ trách; tối đa 30."""
    skip = {u for u in exclude if u}
    seen: dict[str, None] = {}
    for u in users:
        u = str(u).strip()
        if u and u not in skip:
            seen.setdefault(u, None)
    out = list(seen)
    if len(out) > MAX_WATCHERS:
        raise InvalidArgumentError(f"Tối đa {MAX_WATCHERS} người quan sát.")
    return out


@dataclass(frozen=True)
class TaskDraft:
    title: str
    assignee: str
    due_date: date | None


def clean_tasks(rows: Sequence[Mapping[str, Any]]) -> list[TaskDraft]:
    if not rows:
        raise InvalidArgumentError("Chưa có việc nào để giao.")
    if len(rows) > MAX_TASKS:
        raise InvalidArgumentError(f"Tối đa {MAX_TASKS} việc mỗi lần giao.")
    out: list[TaskDraft] = []
    for r in rows:
        title = str(r.get("title", "")).strip()
        if not title:
            raise InvalidArgumentError("Tiêu đề việc bắt buộc.")
        if len(title) > MAX_TITLE:
            raise InvalidArgumentError(f"Tiêu đề việc tối đa {MAX_TITLE} ký tự.")
        out.append(
            TaskDraft(
                title, str(r.get("assignee", "")).strip(), parse_day(r.get("due_date"), "Hạn")
            )
        )
    return out


def template_tasks(status: str, giai_doan: str, today: date) -> list[dict[str, str]]:
    """Việc mẫu theo giai đoạn hiện tại của gói (cột 5 nhận diện qua nhãn giai đoạn)."""
    col = kb.column_of(status)
    if col == kb.C_OPENING and kb.column_of_giai_doan(giai_doan) == kb.C_RESULT:
        col = kb.C_RESULT
    return [
        {"title": t, "due_date": (today + timedelta(days=d)).isoformat()}
        for t, d in TASK_TEMPLATES[col]
    ]
