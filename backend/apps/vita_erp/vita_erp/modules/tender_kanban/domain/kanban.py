# ruff: noqa: E501
"""Kanban gói thầu: 6 cột / 10 status, guard kéo thả, lọc BV/SLA/phụ trách, nhãn hạn (thuần)."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError, VitaError

# ---- 10 status (5 đầu = mở) ----------------------------------------------------------------
S_PLAN = "Theo dõi kế hoạch"
S_INVITE = "Mời thầu"
S_PREPARE = "Chuẩn bị hồ sơ"
S_SUBMITTED = "Đã nộp"
S_OPENING = "Mở thầu & Đánh giá"
S_WON_ALL = "Trúng toàn bộ"
S_WON_PART = "Trúng một phần"
S_LOST = "Trượt"
S_CANCELLED = "Hủy thầu"
S_SIGNED = "Đã ký hợp đồng"

STATUSES: tuple[str, ...] = (
    S_PLAN, S_INVITE, S_PREPARE, S_SUBMITTED, S_OPENING,
    S_WON_ALL, S_WON_PART, S_LOST, S_CANCELLED, S_SIGNED,
)  # fmt: skip
OPEN_STATUSES: frozenset[str] = frozenset(STATUSES[:5])
WON_STATUSES: tuple[str, ...] = (S_WON_ALL, S_WON_PART, S_SIGNED)  # mặc định = phần tử đầu
LOST_STATUSES: tuple[str, ...] = (S_LOST, S_CANCELLED)

# ---- 6 cột ---------------------------------------------------------------------------------
C_NOTICE, C_PREPARE, C_SUBMIT, C_OPENING, C_RESULT, C_FINAL = (
    "thong_bao", "chuan_bi", "nop_thau", "mo_thau", "ket_qua", "thang_thua",
)  # fmt: skip


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    color: str  # tên token màu (FE ánh xạ sang var(--...)), không phải mã màu


COLUMNS: tuple[Column, ...] = (
    Column(C_NOTICE, "Thông báo mời thầu", "gray"),
    Column(C_PREPARE, "Chuẩn bị hồ sơ", "blue"),
    Column(C_SUBMIT, "Nộp thầu", "orange"),
    Column(C_OPENING, "Biên bản mở thầu", "purple"),
    Column(C_RESULT, "Kết quả lựa chọn nhà thầu", "yellow"),
    Column(C_FINAL, "Thắng / Thua", "green"),
)
COLUMN_KEYS: tuple[str, ...] = tuple(c.key for c in COLUMNS)
_LABEL = {c.key: c.label for c in COLUMNS}

_STATUS_COLUMN = {
    S_PLAN: C_NOTICE, S_INVITE: C_NOTICE, S_PREPARE: C_PREPARE, S_SUBMITTED: C_SUBMIT,
    S_OPENING: C_OPENING, S_WON_ALL: C_FINAL, S_WON_PART: C_FINAL, S_SIGNED: C_FINAL,
    S_LOST: C_FINAL, S_CANCELLED: C_FINAL,
}  # fmt: skip

KET_QUA_THANG = "thang"
KET_QUA_THUA = "thua"
FILTERS: tuple[str, ...] = ("tat_ca", "dang_theo", "cho_ket_qua", "cua_toi")
SLA_BUCKETS: tuple[str, ...] = ("overdue", "due_3d", "due_10d", "later", "none")
MAX_CARDS = 300
# Trường chỉ người có quyền xem đầy đủ mới thấy.
RESTRICTED_FIELDS: tuple[str, ...] = (
    "bid_value", "guarantee_amount", "guarantee_bank", "guarantee_expiry",
    "competitor_prices", "result_note",
)  # fmt: skip


class KanbanTransitionError(VitaError):
    code = "ERR_TENDER_KANBAN_TRANSITION"
    http_status = 409


def label_of(column: str) -> str:
    try:
        return _LABEL[column]
    except KeyError:
        raise InvalidArgumentError(f"Cột không tồn tại: {column}") from None


def column_of(status: str) -> str:
    try:
        return _STATUS_COLUMN[status]
    except KeyError:
        raise InvalidArgumentError(f"Status gói thầu không hợp lệ: {status}") from None


def column_of_giai_doan(label: str) -> str | None:
    for c in COLUMNS:
        if c.label == label:
            return c.key
    return None


def is_open(status: str) -> bool:
    return status in OPEN_STATUSES


# ---- Kéo thả --------------------------------------------------------------------------------
@dataclass(frozen=True)
class MovePlan:
    status: str
    giai_doan: str  # nhãn cột đồng bộ với status


def _result_status(ket_qua: str, trang_thai: str) -> str:
    if ket_qua == KET_QUA_THANG:
        group, default = WON_STATUSES, S_WON_ALL
    elif ket_qua == KET_QUA_THUA:
        group, default = LOST_STATUSES, S_LOST
    else:
        raise KanbanTransitionError("Chọn kết quả Thắng hoặc Thua khi chuyển vào cột này.")
    if not trang_thai:
        return default
    if trang_thai not in group:
        raise KanbanTransitionError("Trạng thái chọn không thuộc nhóm kết quả đã chọn.")
    return trang_thai


def plan_move(
    current_status: str, column: str, *, ket_qua: str = "", trang_thai: str = "",
    can_drag: bool = True, current_giai_doan: str = "",
) -> MovePlan:  # fmt: skip
    """Guard kéo thả: kết quả luôn là status HỢP LỆ và nhất quán với cột đích.

    - Quyền kéo = quyền ghi; xem rút gọn không kéo được.
    - Kéo vào đúng cột đang đứng là lỗi (cột Thắng/Thua cho đổi giữa các kết quả khác nhau).
    - Cột 5 chỉ kéo tay: không có status riêng nên status = Mở thầu & Đánh giá, nhãn giai đoạn = cột 5.
    - Cột Thắng/Thua bắt buộc `ket_qua`.
    """
    if not can_drag:
        raise PermissionDeniedError("Bạn chỉ xem được gói thầu này, không chuyển cột được.")
    label = label_of(column)  # cột lạ -> lỗi
    here = column_of(current_status)  # status lạ -> lỗi
    if here == C_OPENING and column_of_giai_doan(current_giai_doan) == C_RESULT:
        here = C_RESULT
    if column == C_FINAL:
        new = _result_status(ket_qua, trang_thai)
        if new == current_status:
            raise KanbanTransitionError("Gói thầu đang ở kết quả này rồi.")
        return MovePlan(new, label)
    if column == here:
        raise KanbanTransitionError("Gói thầu đang ở cột này rồi.")
    if column == C_NOTICE:
        new = current_status if current_status in (S_PLAN, S_INVITE) else S_INVITE
    elif column == C_PREPARE:
        new = S_PREPARE
    elif column == C_SUBMIT:
        new = S_SUBMITTED
    else:  # C_OPENING và C_RESULT
        new = S_OPENING
    return MovePlan(new, label)


def giai_doan_of(status: str) -> str:
    return _LABEL[column_of(status)]


def reconcile(status: str, giai_doan: str) -> MovePlan:
    """Hook lưu: giai_doan rỗng -> suy từ status; cặp nhất quán -> giữ; chỉ giai_doan khác -> status theo."""
    if not giai_doan:
        return MovePlan(status, giai_doan_of(status))
    col = column_of_giai_doan(giai_doan)
    if col is None:
        raise InvalidArgumentError(f"Giai đoạn không hợp lệ: {giai_doan}")
    if column_of(status) == col or (col == C_RESULT and status == S_OPENING):
        return MovePlan(status, giai_doan)
    if col == C_FINAL:
        raise KanbanTransitionError("Sang Thắng/Thua cần có status kết quả.")
    return plan_move(status, col, can_drag=True)


# ---- Thẻ, quyền xem, lọc --------------------------------------------------------------------
@dataclass(frozen=True)
class TenderCard:
    name: str
    tender_name: str
    customer: str  # bệnh viện / đơn vị mời thầu
    status: str
    giai_doan: str = ""
    bid_close: date | None = None
    handler: str = ""
    phu_trach: str = ""
    sales_person: str = ""
    watchers: frozenset[str] = frozenset()
    task_assignees: frozenset[str] = frozenset()
    notice_no: str = ""
    bid_value: Decimal | None = None
    guarantee_amount: Decimal | None = None
    guarantee_bank: str = ""
    guarantee_expiry: date | None = None
    competitor_prices: str = ""
    result_note: str = ""
    restricted: bool = False  # True = đã che các trường nhạy cảm


def view_level(card: TenderCard, user: str, *, can_write: bool) -> str:
    """full: quyền ghi / phụ trách / Sale phụ trách / quan sát; brief: chỉ làm việc con."""
    if (
        can_write
        or user in (card.handler, card.phu_trach, card.sales_person)
        or (user in card.watchers)
    ):
        return "full"
    if user in card.task_assignees:
        return "brief"
    return "none"


def redact(card: TenderCard) -> TenderCard:
    return replace(
        card, bid_value=None, guarantee_amount=None, guarantee_bank="", guarantee_expiry=None,
        competitor_prices="", result_note="", restricted=True,
    )  # fmt: skip


def is_mine(card: TenderCard, user: str) -> bool:
    return user in (card.handler, card.phu_trach, card.sales_person) or user in (
        card.watchers | card.task_assignees
    )


def _fold(text: str) -> str:
    d = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in d if unicodedata.category(c) != "Mn").lower().strip()


def sla_bucket(bid_close: date | None, today: date) -> str:
    """SLA tính thuần từ hạn đóng thầu: overdue | due_3d | due_10d | later | none."""
    if bid_close is None:
        return "none"
    left = (bid_close - today).days
    if left < 0:
        return "overdue"
    if left <= 3:
        return "due_3d"
    if left <= 10:
        return "due_10d"
    return "later"


@dataclass(frozen=True)
class BoardFilter:
    kind: str = "tat_ca"
    search: str = ""
    hospital: str = ""  # lọc BV (khách) theo chứa chuỗi, không phân biệt dấu
    sla: str = ""  # một giá trị của SLA_BUCKETS; rỗng = không lọc
    owner: str = ""  # người phụ trách (handler / phu_trach / sales_person)


def _match_kind(card: TenderCard, kind: str, user: str) -> bool:
    if kind == "tat_ca":
        return True
    if kind == "dang_theo":
        return is_open(card.status)
    if kind == "cho_ket_qua":
        return card.status in (S_SUBMITTED, S_OPENING)
    if kind == "cua_toi":
        return is_mine(card, user)
    raise InvalidArgumentError(f"Bộ lọc không hợp lệ: {kind}")


def filter_cards(
    cards: Sequence[TenderCard], flt: BoardFilter, user: str, today: date
) -> tuple[TenderCard, ...]:
    if flt.sla and flt.sla not in SLA_BUCKETS:
        raise InvalidArgumentError(f"Bộ lọc SLA không hợp lệ: {flt.sla}")
    needle, hosp, own = _fold(flt.search), _fold(flt.hospital), flt.owner.strip()
    out: list[TenderCard] = []
    for c in cards:
        if not _match_kind(c, flt.kind, user):
            continue
        if flt.sla and sla_bucket(c.bid_close, today) != flt.sla:
            continue
        if hosp and hosp not in _fold(c.customer):
            continue
        if own and own not in (c.handler, c.phu_trach, c.sales_person):
            continue
        if needle:
            hay = _fold(
                " ".join((c.tender_name, c.customer, c.status, c.giai_doan, c.notice_no, c.name,
                          c.handler, c.phu_trach))
            )  # fmt: skip
            if needle not in hay:
                continue
        out.append(c)
    # hạn đóng tăng dần, thẻ không có hạn xuống cuối; hoà theo tên để ổn định
    out.sort(key=lambda c: (c.bid_close is None, c.bid_close or date.max, c.name))
    return tuple(out[:MAX_CARDS])


@dataclass(frozen=True)
class DeadlineLabel:
    kind: str  # overdue | red | orange | green | date | hidden | none
    text: str


def deadline_label(card: TenderCard, today: date) -> DeadlineLabel:
    """Nhãn hạn: tô màu chỉ ở 2 cột đầu; từ Nộp thầu chỉ hiện ngày; có kết quả cuối thì ẩn."""
    if card.bid_close is None:
        return DeadlineLabel("none", "")
    col = column_of(card.status)
    ddmm = card.bid_close.strftime("%d/%m")
    if col == C_FINAL:
        return DeadlineLabel("hidden", "")
    if col not in (C_NOTICE, C_PREPARE):
        return DeadlineLabel("date", ddmm)
    left = (card.bid_close - today).days
    if left < 0:
        return DeadlineLabel("overdue", f"Đã đóng {ddmm}")
    if left <= 3:
        return DeadlineLabel("red", ddmm)
    if left <= 10:
        return DeadlineLabel("orange", ddmm)
    return DeadlineLabel("green", ddmm)


@dataclass(frozen=True)
class BoardColumn:
    column: Column
    cards: tuple[TenderCard, ...]


def build_board(
    cards: Sequence[TenderCard], flt: BoardFilter, user: str, today: date
) -> tuple[BoardColumn, ...]:
    """Xếp thẻ (đã lọc) vào 6 cột theo giai đoạn: giai_doan = cột 5 thì vào cột 5 dù status là Mở thầu."""
    picked = filter_cards(cards, flt, user, today)
    buckets: dict[str, list[TenderCard]] = {k: [] for k in COLUMN_KEYS}
    for c in picked:
        col = column_of(c.status)
        if col == C_OPENING and column_of_giai_doan(c.giai_doan) == C_RESULT:
            col = C_RESULT
        buckets[col].append(c)
    return tuple(BoardColumn(c, tuple(buckets[c.key])) for c in COLUMNS)
