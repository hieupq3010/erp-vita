"""Trung tâm gom hàng MOQ: thanh tiến độ xếp chồng, trạng thái rổ, 3 phương án ExpiryRiskIndex, giá vốn đơn vị.

Hàm thuần, Decimal; không import frappe.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from vita_erp.vita_core.money import largest_remainder, quantize

from .moq_copurchase import (
    COPURCHASE_OR_EXCEPTION,
    classify_risk,
    expiry_risk_index,
)
from .tower import COUNTED, EXTERNAL, PROACTIVE, PoolLineVal

ZERO = Decimal(0)
DEADLINE_WINDOW_HOURS = 72
_WEIGHT_SCALE = Decimal(1_000_000)
SAFE_WINDOW_RATIO = Decimal("0.6667")  # 2/3 hạn dùng còn lại khi về kho là cửa sổ an toàn

OPEN_INTERNAL = "OPEN_INTERNAL"
OPEN_COPURCHASE = "OPEN_COPURCHASE"
MOQ_MET = "MOQ_MET"
DEADLINE_ALERT = "DEADLINE_ALERT"
EXCEPTION_APPROVAL = "EXCEPTION_APPROVAL"
LOCKED = "LOCKED"
PO_ISSUED = "PO_ISSUED"
POOL_STATUSES = (
    OPEN_INTERNAL,
    OPEN_COPURCHASE,
    MOQ_MET,
    DEADLINE_ALERT,
    EXCEPTION_APPROVAL,
    LOCKED,
    PO_ISSUED,
)

SEG_REQUIRED = "INTERNAL_REQUIRED"
SEG_PLANNED = "INTERNAL_PLANNED"
SEG_PARTNER = "PARTNER"
SEG_SHORTFALL = "SHORTFALL"


@dataclass(frozen=True)
class Segment:
    key: str
    qty: Decimal
    pct: Decimal  # phần trăm của thanh; tổng 4 đoạn == 100 (hoặc 0 khi không có số liệu)


def hours_left(deadline: datetime | None, now: datetime) -> int | None:
    """Số giờ còn lại đến hạn đặt hàng (âm = quá hạn); None nếu rổ chưa có hạn."""
    if deadline is None:
        return None
    return int((deadline - now).total_seconds() // 3600)


def committed(lines: Sequence[PoolLineVal]) -> dict[str, Decimal]:
    """SL theo nhóm: nội bộ bắt buộc, nội bộ dự kiến, đối tác đã xác nhận/đặt cọc, đối tác chờ xác nhận."""
    req = plan = partner = pending = ZERO
    for ln in lines:
        if ln.commitment_status == "WITHDRAWN":
            continue
        if ln.participant_type == EXTERNAL:
            if ln.commitment_status in COUNTED:
                partner += ln.qty
            else:
                pending += ln.qty
        elif ln.participant_type == PROACTIVE:
            plan += ln.qty
        else:
            req += ln.qty
    return {"required": req, "planned": plan, "partner": partner, "pending": pending}


def segments(lines: Sequence[PoolLineVal], moq_qty: Decimal) -> list[Segment]:
    """4 đoạn của thanh xếp chồng: Nội bộ bắt buộc / Nội bộ dự kiến / Đối tác mua chung / Thiếu MOQ.

    Mẫu số = max(MOQ, tổng đã cam kết) nên thanh luôn đầy 100% và không tràn; phần trăm chia bằng
    Largest Remainder (1 chữ số thập phân) để cộng đúng 100.0.
    """
    if moq_qty < 0:
        raise ValueError("moq must be >= 0")
    c = committed(lines)
    total = c["required"] + c["planned"] + c["partner"]
    shortfall = max(ZERO, moq_qty - total)
    qtys = [c["required"], c["planned"], c["partner"], shortfall]
    keys = [SEG_REQUIRED, SEG_PLANNED, SEG_PARTNER, SEG_SHORTFALL]
    if sum(qtys, ZERO) == 0:
        return [Segment(k, q, ZERO) for k, q in zip(keys, qtys, strict=True)]
    # trọng số nhân 10^6 để số lượng lẻ (vd 0,001) không bị cắt về 0 khi Largest Remainder quy về nguyên
    pcts = largest_remainder(Decimal(100), [q * _WEIGHT_SCALE for q in qtys], 1)
    return [Segment(k, q, p) for k, q, p in zip(keys, qtys, pcts, strict=True)]


def pool_status(
    pool_type: str,
    *,
    locked: bool,
    po_reference: str,
    exception_requested: bool,
    moq_ok: bool,
    remaining_hours: int | None,
) -> str:
    """Trạng thái hiển thị của rổ (suy ra từ dữ liệu, không lưu lệch)."""
    if po_reference:
        return PO_ISSUED
    if locked:
        return LOCKED
    if exception_requested:
        return EXCEPTION_APPROVAL
    if moq_ok:
        return MOQ_MET
    if remaining_hours is not None and remaining_hours <= DEADLINE_WINDOW_HOURS:
        return DEADLINE_ALERT
    return OPEN_COPURCHASE if pool_type == "CO_PURCHASE" else OPEN_INTERNAL


def safe_window_months(shelf_life_months: Decimal, ratio: Decimal = SAFE_WINDOW_RATIO) -> Decimal:
    if shelf_life_months <= 0 or ratio <= 0:
        raise ValueError("shelf life and ratio must be positive")
    return shelf_life_months * ratio


@dataclass(frozen=True)
class RiskOption:
    code: str  # SELF_ABSORB | INTERNAL_POOL | CO_PURCHASE
    absorbed_qty: Decimal  # phần ta tự tiêu thụ ngoài nhu cầu đã cam kết
    m_consume: Decimal | None  # tháng cần để tiêu hết phần đó (None = không có nhu cầu nền)
    index: Decimal | None  # ExpiryRiskIndex = m_consume / m_safe_window
    risk: str  # nhãn classify_risk
    available: bool


@dataclass(frozen=True)
class DecisionCard:
    gap: Decimal
    safe_window: Decimal
    options: tuple[RiskOption, ...]
    recommended: str
    needs_exception: bool


def _option(
    code: str, absorbed: Decimal, monthly: Decimal, window: Decimal, available: bool
) -> RiskOption:
    if absorbed <= 0:
        return RiskOption(code, ZERO, ZERO, ZERO, classify_risk(ZERO), available)
    if monthly <= 0:
        return RiskOption(code, absorbed, None, None, COPURCHASE_OR_EXCEPTION, available)
    m = absorbed / monthly
    idx = expiry_risk_index(m, window)
    return RiskOption(code, absorbed, m, idx, classify_risk(idx), available)


def decision_card(
    moq_qty: Decimal,
    required: Decimal,
    planned: Decimal,
    partner: Decimal,
    monthly_demand: Decimal,
    shelf_life_months: Decimal,
    pool_type: str,
) -> DecisionCard:
    """So 3 phương án lấp phần thiếu MOQ (gap = MOQ - nhu cầu nội bộ bắt buộc) theo ExpiryRiskIndex.

    - SELF_ABSORB: tự gánh cả phần thiếu.
    - INTERNAL_POOL: trừ phần nội bộ dự kiến (chi nhánh/kho khác chủ động đặt thêm). Cần có phần dự kiến.
    - CO_PURCHASE: trừ thêm phần đối tác đã cam kết. Cần rổ mua chung có đối tác đã cam kết.
    Khuyến nghị: phương án khả dụng đầu tiên (theo thứ tự trên) có chỉ số <= 0,6; nếu không có thì <= 1,0;
    nếu vẫn không có thì phương án chỉ số thấp nhất kèm cờ cần duyệt ngoại lệ.
    """
    if min(moq_qty, required, planned, partner, monthly_demand) < 0:
        raise ValueError("quantities must be >= 0")
    window = safe_window_months(shelf_life_months)
    gap = max(ZERO, moq_qty - required)
    opts = (
        _option("SELF_ABSORB", gap, monthly_demand, window, True),
        _option(
            "INTERNAL_POOL",
            max(ZERO, gap - planned),
            monthly_demand,
            window,
            planned > 0,
        ),
        _option(
            "CO_PURCHASE",
            max(ZERO, gap - planned - partner),
            monthly_demand,
            window,
            pool_type == "CO_PURCHASE" and partner > 0,
        ),
    )
    usable = [o for o in opts if o.available]
    pick: RiskOption | None = None
    for limit in (Decimal("0.6"), Decimal(1)):
        pick = next((o for o in usable if o.index is not None and o.index <= limit), None)
        if pick is not None:
            break
    needs_exception = pick is None
    if pick is None:
        ranked = sorted(usable, key=lambda o: (o.index is None, o.index or ZERO))
        pick = ranked[0]
    return DecisionCard(gap, window, opts, pick.code, needs_exception)


def unit_landed_cost(fob_value: Decimal, shared_cost: Decimal, qty: Decimal) -> Decimal:
    """Giá vốn đơn vị về kho = (FOB + chi phí chung phân bổ) / SL, làm tròn VND."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    return quantize((fob_value + shared_cost) / qty, 0)
