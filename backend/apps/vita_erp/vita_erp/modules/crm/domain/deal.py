# ruff: noqa: E501
"""Deal: 7 luồng bán hàng, bước (xác suất, ngày tối đa), guard chuyển bước, dòng sản phẩm, phễu."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError, VitaError
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import quantize

WON = "Thắng"
LOST = "Thua"
MAX_LINES = 100


class DealTransitionError(VitaError):
    code = "ERR_CRM_DEAL_TRANSITION"
    http_status = 409


@dataclass(frozen=True)
class Stage:
    name: str
    probability: int
    max_days: int | None  # None = bước cuối, không có SLA

    @property
    def terminal(self) -> bool:
        return self.name in (WON, LOST)


def _flow(*steps: tuple[str, int, int]) -> tuple[Stage, ...]:
    return (*(Stage(n, p, d) for n, p, d in steps), Stage(WON, 100, None), Stage(LOST, 0, None))


_DEVICE = _flow(
    ("Xác định nhu cầu", 10, 30), ("Trình bày & Demo", 20, 30), ("Báo giá & Hồ sơ", 40, 60),
    ("Đấu thầu / Chào giá", 60, 90), ("Thương thảo & Ký HĐ", 90, 30),
)  # fmt: skip

PIPELINES: Mapping[str, tuple[Stage, ...]] = {
    "Bệnh viện - Thiết bị": _DEVICE,
    "Bệnh viện - Vật tư tiêu hao": _flow(
        ("Listing", 15, 60), ("Báo giá & Hồ sơ", 40, 45), ("Đấu thầu / Chào giá", 60, 90),
        ("Thương thảo & Ký HĐ", 90, 30),
    ),
    "Doanh nghiệp - OxyLife B2B": _flow(
        ("Đánh giá cơ hội", 10, 14), ("Gặp gỡ & Demo", 25, 21), ("Khảo sát kỹ thuật", 40, 21),
        ("Giải pháp & Báo giá", 60, 30), ("Đàm phán & Phê duyệt", 80, 30),
    ),
    "Khách lẻ - OxyLife Home": _flow(
        ("Mới", 10, 3), ("Tư vấn", 25, 7), ("Trải nghiệm", 50, 7), ("Báo giá & Đàm phán", 75, 7),
    ),
    # Xác suất/ngày tối đa của luồng này là đề xuất IT, chờ Kinh doanh duyệt.
    "OxyLife cá nhân": _flow(
        ("Tìm hiểu nhu cầu", 10, 3), ("Tư vấn & giới thiệu", 20, 7),
        ("Tham quan showroom & trải nghiệm", 35, 14), ("Demo", 50, 7), ("Báo giá cho khách", 60, 14),
        ("Khảo sát mặt bằng", 70, 7), ("Ký HĐ & thanh toán đợt 1", 90, 14),
        ("Bàn giao & lắp đặt", 95, 30), ("Thanh toán đợt cuối", 98, 30),
        ("Chăm sóc sau lắp đặt", 99, 30),
    ),
    "OxyLife Bệnh viện": _flow(
        ("Tư vấn", 15, 30), ("Báo giá & Hồ sơ", 40, 60), ("Đấu thầu", 60, 90),
        ("Báo giá sau thầu", 85, 30), ("Thanh toán", 95, 60),
    ),
    # HBO / thiết bị khác tạm dùng các bước của luồng Thiết bị.
    "HBO / Thiết bị khác": _DEVICE,
}  # fmt: skip

PRODUCT_LINE_BY_PIPELINE: Mapping[str, str] = {
    "OxyLife Bệnh viện": "Thiết bị - OxyLife BV",
    "OxyLife cá nhân": "Thiết bị - OxyLife cá nhân",
}
PHASES: tuple[str, ...] = ("Tiếp cận", "Đánh giá nhu cầu", "Đề xuất", "Quyết định", "Kết quả")


def stages_of(pipeline: str) -> tuple[Stage, ...]:
    try:
        return PIPELINES[pipeline]
    except KeyError:
        raise InvalidArgumentError(f"Luồng bán hàng không tồn tại: {pipeline}") from None


def get_stage(pipeline: str, stage: str) -> Stage:
    for s in stages_of(pipeline):
        if s.name == stage:
            return s
    raise InvalidArgumentError(f"Bước '{stage}' không thuộc luồng '{pipeline}'")


def first_stage(pipeline: str) -> Stage:
    return stages_of(pipeline)[0]


def phase_of(stage: Stage) -> str:
    """Giai đoạn chung suy từ xác suất (quy ước IT, chờ Kinh doanh xác nhận)."""
    if stage.terminal:
        return PHASES[4]
    if stage.probability <= 10:
        return PHASES[0]
    if stage.probability <= 40:
        return PHASES[1]
    if stage.probability <= 75:
        return PHASES[2]
    return PHASES[3]


def status_of(stage: Stage) -> str:
    return {WON: "Won", LOST: "Lost"}.get(stage.name, "Open")


def product_line_of(pipeline: str) -> str | None:
    return PRODUCT_LINE_BY_PIPELINE.get(pipeline)


@dataclass(frozen=True)
class StageChange:
    pipeline: str
    stage: str
    probability: int
    status: str
    lost_reason: str


def check_stage_change(
    pipeline: str, current: str, new: str, *, lost_reason: str = "", reopen: bool = False
) -> StageChange:
    """Guard chuyển bước. Bước phải thuộc luồng; không đứng yên; Thua cần lý do.

    Deal đã Thắng/Thua chỉ mở lại khi `reopen=True` và đích là bước đang mở. Không có ma trận cứng
    giữa các bước mở (kéo thả bất kỳ), đúng manifest.
    """
    cur = get_stage(pipeline, current)
    nxt = get_stage(pipeline, new)
    if cur.name == nxt.name:
        raise DealTransitionError("Deal đang ở bước này rồi.")
    if cur.terminal and not (reopen and not nxt.terminal):
        raise DealTransitionError("Deal đã đóng, cần mở lại trước khi đổi bước.")
    if nxt.name == LOST and not lost_reason.strip():
        raise DealTransitionError("Chuyển sang Thua bắt buộc nhập lý do.")
    return StageChange(pipeline, nxt.name, nxt.probability, status_of(nxt), lost_reason.strip())


def reachable_stages(pipeline: str, current: str, *, reopen: bool = False) -> tuple[str, ...]:
    """Các bước có thể kéo tới (để FE tô vùng thả); suy từ chính guard để không lệch."""
    out: list[str] = []
    for s in stages_of(pipeline):
        try:
            check_stage_change(pipeline, current, s.name, lost_reason="x", reopen=reopen)
        except VitaError:
            continue
        out.append(s.name)
    return tuple(out)


@dataclass(frozen=True)
class SlaStatus:
    days_in_stage: int
    max_days: int | None
    overdue: bool
    days_over: int


def stage_sla(stage: Stage, since: date, today: date) -> SlaStatus:
    days = max((today - since).days, 0)
    if stage.max_days is None:
        return SlaStatus(days, None, False, 0)
    over = max(days - stage.max_days, 0)
    return SlaStatus(days, stage.max_days, over > 0, over)


@dataclass(frozen=True)
class DealLine:
    item: str
    qty: Decimal
    rate: Decimal


def clean_lines(lines: Sequence[DealLine]) -> tuple[DealLine, ...]:
    """Bỏ dòng trống (không mã, qty=0, rate=0); qty>0, rate>=0; tối đa 100 dòng."""
    kept: list[DealLine] = []
    for ln in lines:
        if not ln.item.strip() and ln.qty == 0 and ln.rate == 0:
            continue
        if not ln.item.strip():
            raise InvalidArgumentError("Dòng sản phẩm thiếu mã hàng")
        if ln.qty <= 0:
            raise InvalidArgumentError("Số lượng phải lớn hơn 0")
        if ln.rate < 0:
            raise InvalidArgumentError("Đơn giá không được âm")
        kept.append(ln)
    if len(kept) > MAX_LINES:
        raise InvalidArgumentError(f"Tối đa {MAX_LINES} dòng sản phẩm")
    return tuple(kept)


def line_amount(line: DealLine) -> Decimal:
    return quantize(line.qty * line.rate)


def deal_value(lines: Sequence[DealLine], manual_amount: Decimal) -> Decimal:
    """Có dòng -> tổng dòng do SERVER tính (bỏ số nhập tay); không dòng -> số nhập tay (>= 0)."""
    kept = clean_lines(lines)
    if kept:
        total = sum((line_amount(x) for x in kept), Decimal(0))
    else:
        if manual_amount < 0:
            raise InvalidArgumentError("Giá trị deal không được âm")
        total = quantize(manual_amount)
    assert_invariant(total >= 0, "crm.deal_value_non_negative")
    return total


@dataclass(frozen=True)
class FunnelDeal:
    pipeline: str
    sales_person: str
    amount: Decimal
    probability: int
    status: str


def weighted_pipeline(deals: Sequence[FunnelDeal]) -> dict[str, Decimal]:
    """Phễu có trọng số = Σ giá trị x xác suất / 100 theo luồng (chỉ deal đang mở)."""
    out: dict[str, Decimal] = {}
    for d in deals:
        if d.status == "Open":
            out[d.pipeline] = out.get(d.pipeline, Decimal(0)) + d.amount * d.probability / 100
    return {k: quantize(v) for k, v in out.items()}


def weighted_by_sales(deals: Sequence[FunnelDeal]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for d in deals:
        if d.status == "Open":
            out[d.sales_person] = (
                out.get(d.sales_person, Decimal(0)) + d.amount * d.probability / 100
            )
    return {k: quantize(v) for k, v in out.items()}
