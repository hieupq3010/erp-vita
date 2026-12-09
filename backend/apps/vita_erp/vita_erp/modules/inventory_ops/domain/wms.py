"""Hàm thuần của màn Kho kiểu Base/novamed: nhóm việc theo bước, chuyến giao, tiền thủ kho giữ,
cảnh báo cận hạn/dưới tồn tối thiểu, quy đổi "2 thùng + 7 túi". Không I/O, Decimal."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .common import ZERO
from .errors import InventoryOpsError
from .job import DISPLAY_ORDER, Stage, expiry_band

TERMINAL = frozenset({Stage.DONE, Stage.FAILED, Stage.CANCELLED})
MAX_TRIP_JOBS = 50


# ---- 1. Nhóm việc theo bước (G073) ------------------------------------------------------------
@dataclass(frozen=True)
class JobCard:
    name: str
    stage: Stage
    owner: str
    ship_method: str
    pending_action: str = ""


def group_by_stage(
    jobs: Iterable[JobCard], *, owner: str = "", ship_method: str = ""
) -> dict[str, list[JobCard]]:
    """Cột theo DISPLAY_ORDER (Chờ gửi đứng đầu); lọc chủ hàng + cách giao; Hoàn tất/Hủy bị ẩn."""
    out: dict[str, list[JobCard]] = {s.value: [] for s in DISPLAY_ORDER}
    for j in jobs:
        if j.stage in (Stage.DONE, Stage.CANCELLED):
            continue
        if owner and j.owner != owner:
            continue
        if ship_method and j.ship_method != ship_method:
            continue
        out[j.stage.value].append(j)
    return out


# ---- 2. Quy đổi đơn vị (G080) -----------------------------------------------------------------
def format_packs(qty: Decimal, factor: Decimal, big_uom: str, small_uom: str) -> str:
    """qty tính theo đơn vị nhỏ; `factor` = số đơn vị nhỏ trong 1 đơn vị lớn. "2 thùng + 7 túi"."""
    if qty < 0:
        raise InventoryOpsError("số lượng không âm")
    if factor <= 1:
        return f"{_n(qty)} {small_uom}"
    big, rest = divmod(qty, factor)
    parts: list[str] = []
    if big > 0:
        parts.append(f"{_n(big)} {big_uom}")
    if rest > 0 or not parts:
        parts.append(f"{_n(rest)} {small_uom}")
    return " + ".join(parts)


def _n(v: Decimal) -> str:
    s = format(v.normalize(), "f")
    return s


# ---- 3. Chuyến tự giao (G081) -----------------------------------------------------------------
@dataclass(frozen=True)
class TripJob:
    name: str
    stage: Stage
    seq: int


def trip_state(jobs: Sequence[TripJob]) -> str:
    """Trạng thái suy ra từ việc trong chuyến: Trống | Chuẩn bị | Đang chạy | Hoàn tất."""
    if not jobs:
        return "Trống"
    if all(j.stage in TERMINAL for j in jobs):
        return "Hoàn tất"
    if any(j.stage is Stage.IN_DELIVERY or j.stage in TERMINAL for j in jobs):
        return "Đang chạy"
    return "Chuẩn bị"


def can_join_trip(stage: Stage, ship_method: str, current_trip: str) -> None:
    if current_trip:
        raise InventoryOpsError("việc đã nằm trong một chuyến khác")
    if ship_method != "Tự giao":
        raise InventoryOpsError("chỉ việc Tự giao mới đưa vào chuyến")
    if stage not in (Stage.PICKED, Stage.IN_DELIVERY, Stage.NEED_PICK):
        raise InventoryOpsError("chỉ đưa vào chuyến việc chưa kết thúc")


def reorder_seq(order: Sequence[str], moved: str, new_index: int) -> list[str]:
    """Đưa `moved` tới vị trí `new_index` (kẹp trong biên); trả thứ tự mới."""
    if moved not in order:
        raise InventoryOpsError("việc không thuộc chuyến")
    rest = [x for x in order if x != moved]
    i = max(0, min(new_index, len(rest)))
    rest.insert(i, moved)
    return rest


# ---- 4. Tiền thủ kho giữ & bàn giao (G082) ----------------------------------------------------
@dataclass(frozen=True)
class CashEvent:
    owner: str
    kind: str  # COLLECT (thu hộ) | HANDOVER (đã bàn giao) | SHIP_ADVANCE (ứng phí ship)
    amount: Decimal


def cash_held(events: Iterable[CashEvent]) -> dict[str, dict[str, Decimal]]:
    """Mỗi chủ hàng: thu hộ, đã bàn giao, phí ship đã ứng, và số đang giữ = thu - bàn giao.
    Phí ship ứng được trừ khi bàn giao nên `holding` = thu - bàn giao - ứng (không âm)."""
    acc: dict[str, dict[str, Decimal]] = {}
    for e in events:
        if e.amount < 0:
            raise InventoryOpsError("số tiền không âm")
        d = acc.setdefault(e.owner, {"collected": ZERO, "handed": ZERO, "advance": ZERO})
        key = {"COLLECT": "collected", "HANDOVER": "handed", "SHIP_ADVANCE": "advance"}.get(e.kind)
        if key is None:
            raise InventoryOpsError(f"loại tiền không biết: {e.kind}")
        d[key] += e.amount
    for d in acc.values():
        d["holding"] = max(ZERO, d["collected"] - d["handed"] - d["advance"])
    return acc


def validate_handover(holding: Decimal, amount: Decimal) -> None:
    if amount <= 0:
        raise InventoryOpsError("số tiền bàn giao phải > 0")
    if amount > holding:
        raise InventoryOpsError("bàn giao vượt số tiền đang giữ")


# ---- 5. Cận hạn / dưới tồn tối thiểu (G078) / tồn theo hạn (G079) ------------------------------
@dataclass(frozen=True)
class LotRow:
    warehouse: str
    item: str
    lot: str
    qty: Decimal
    expiry: date | None


def expiring_lots(
    rows: Iterable[LotRow], today: date, within_days: int = 270
) -> list[dict[str, object]]:
    """Lô còn tồn có hạn trong `within_days` ngày (kể cả đã quá hạn), sắp theo hạn."""
    out: list[dict[str, object]] = []
    for r in rows:
        if r.qty <= 0 or r.expiry is None:
            continue
        days = (r.expiry - today).days
        if days <= within_days:
            out.append(
                {
                    "warehouse": r.warehouse,
                    "item": r.item,
                    "lot": r.lot,
                    "qty": str(r.qty),
                    "expiry": r.expiry.isoformat(),
                    "days_left": days,
                    "band": "expired" if days < 0 else expiry_band(r.expiry, today),
                }
            )
    return sorted(out, key=lambda x: (int(str(x["days_left"])), str(x["item"]), str(x["lot"])))


def below_reorder(
    on_hand: Mapping[str, Decimal], reorder_level: Mapping[str, Decimal]
) -> list[dict[str, str]]:
    """Mặt hàng có tồn < mức tối thiểu (reorder level > 0); thiếu bao nhiêu để về mức."""
    out: list[dict[str, str]] = []
    for item, level in reorder_level.items():
        if level <= 0:
            continue
        have = on_hand.get(item, ZERO)
        if have < level:
            out.append(
                {
                    "item": item,
                    "on_hand": str(have),
                    "reorder_level": str(level),
                    "short": str(level - have),
                }
            )
    return sorted(out, key=lambda x: (-Decimal(x["short"]), x["item"]))


def group_stock_by_owner(
    rows: Iterable[LotRow], owner_of: Mapping[str, str], today: date
) -> list[dict[str, object]]:
    """Chủ hàng -> mặt hàng -> lô (kèm band hạn dùng: đỏ <6 tháng, vàng <9 tháng)."""
    tree: dict[str, dict[str, list[LotRow]]] = {}
    for r in rows:
        if r.qty <= 0:
            continue
        tree.setdefault(owner_of.get(r.item, "") or "Chưa gán chủ hàng", {}).setdefault(
            r.item, []
        ).append(r)
    out: list[dict[str, object]] = []
    for owner in sorted(tree):
        items: list[dict[str, object]] = []
        for item in sorted(tree[owner]):
            lots = sorted(tree[owner][item], key=lambda x: (x.expiry or date.max, x.lot))
            items.append(
                {
                    "item": item,
                    "qty": str(sum((x.qty for x in lots), ZERO)),
                    "lots": [
                        {
                            "warehouse": x.warehouse,
                            "lot": x.lot,
                            "qty": str(x.qty),
                            "expiry": x.expiry.isoformat() if x.expiry else None,
                            "band": expiry_band(x.expiry, today),
                        }
                        for x in lots
                    ],
                }
            )
        out.append(
            {
                "owner": owner,
                "items": items,
                "qty": str(sum((Decimal(str(i["qty"])) for i in items), ZERO)),
            }
        )
    return out


# ---- 6. Sinh việc kho từ đơn bán (G083) -------------------------------------------------------
def job_id_for_order(order: str) -> str:
    return f"SO:{order}"


def pii_due(
    delivered_on: date | None, stage: Stage, purged: bool, today: date, days: int = 30
) -> bool:
    return (
        stage in TERMINAL
        and delivered_on is not None
        and not purged
        and (today - delivered_on).days >= days
    )
