"""CTV/Partner: hồ sơ, trạng thái, thuế TNCN, lô chi hoa hồng, phần giữ lại.

Hàm thuần (Decimal, không I/O). Quy tắc thuế TNCN trùng `hrm_comp.domain.compensation.pit_for`
(khấu trừ 10% khi một lần chi >= ngưỡng 5.000.000 hoặc cá nhân yêu cầu; cam kết mẫu 08 thì không
khấu trừ). Module không được import module khác nên hàm được lặp lại ở đây và có test đối chiếu.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.invariants import assert_invariant

ZERO = Decimal(0)
HUNDRED = Decimal(100)

CTV = "CTV"
SALE = "SALE"
HANDLER = "ORDER_HANDLER"
PARTNER_TYPES = (CTV, SALE, HANDLER)
PENDING, ACTIVE, REJECTED, LOCKED = "PENDING", "ACTIVE", "REJECTED", "LOCKED"
STATUSES = (PENDING, ACTIVE, REJECTED, LOCKED)
FREQ_WEEKLY, FREQ_MONTHLY, FREQ_MIN = "WEEKLY", "MONTHLY", "HOLD_UNTIL_MIN"
FREQUENCIES = (FREQ_WEEKLY, FREQ_MONTHLY, FREQ_MIN)
PIT_TYPES = (CTV, HANDLER)  # thu nhập vãng lai; SALE đi qua bảng lương

_TRANSITIONS: Mapping[str, Mapping[str, str]] = {
    "approve": {PENDING: ACTIVE},
    "reject": {PENDING: REJECTED},
    "lock": {ACTIVE: LOCKED},
    "unlock": {LOCKED: ACTIVE},
}


class PartnerError(VitaError):
    code = "ERR_PARTNER_INVALID"
    http_status = 422


def next_status(current: str, action: str) -> str:
    to = _TRANSITIONS.get(action, {}).get(current)
    if to is None:
        raise PartnerError(f"cannot {action} partner in status {current}")
    return to


_MOBILE = re.compile(r"^(?:\+?84|0)(3|5|7|8|9)\d{8}$")


def normalize_mobile(raw: str) -> str:
    s = re.sub(r"[\s.\-()]", "", raw or "")
    if not _MOBILE.match(s):
        raise PartnerError("invalid mobile number")
    return "0" + s[-9:]


def referral_code(mobile: str, attempt: int = 0) -> str:
    """Mã giới thiệu 8 ký tự, xác định theo (số điện thoại, lần thử); bảng chữ không có 0/O/1/I."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    digest = hashlib.sha256(f"{mobile}:{attempt}".encode()).digest()
    return "".join(alphabet[b % len(alphabet)] for b in digest[:8])


def validate_registration(full_name: str, mobile: str, agreed: bool) -> tuple[str, str]:
    name = (full_name or "").strip()
    if len(name) < 2 or len(name) > 140:
        raise PartnerError("full_name must be 2..140 characters")
    if not agreed:
        raise PartnerError("terms must be accepted")
    return name, normalize_mobile(mobile)


# ---------------------------------------------------------------- OTP
OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5


def hash_otp(mobile: str, code: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{mobile}:{code}".encode()).hexdigest()


def otp_verdict(
    *, stored_hash: str, now_epoch: int, expires_epoch: int, attempts: int, used: bool,
    mobile: str, code: str, salt: str,
) -> str:  # fmt: skip
    """OK | EXPIRED | LOCKED | USED | MISMATCH (so sánh hằng thời gian)."""
    if used:
        return "USED"
    if attempts >= OTP_MAX_ATTEMPTS:
        return "LOCKED"
    if now_epoch > expires_epoch:
        return "EXPIRED"
    ok = hmac.compare_digest(stored_hash, hash_otp(mobile, code, salt))
    return "OK" if ok else "MISMATCH"


# ---------------------------------------------------------------- Thuế TNCN
@dataclass(frozen=True)
class PitParams:
    threshold: Decimal = Decimal(5_000_000)
    rate_pct: Decimal = Decimal(10)


def _vnd(v: Decimal) -> Decimal:
    return v.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def pit_for(
    gross: Decimal, params: PitParams, *, eligible: bool, committed_form08: bool = False,
    requested: bool = False,
) -> Decimal:  # fmt: skip
    if not eligible or committed_form08 or gross <= 0:
        return ZERO
    if gross >= params.threshold or requested:
        return _vnd(gross * params.rate_pct / HUNDRED)
    return ZERO


# ---------------------------------------------------------------- Lô chi
@dataclass(frozen=True)
class PayoutCandidate:
    partner: str
    partner_type: str
    status: str
    frequency: str
    min_custom: Decimal
    has_bank: bool
    commit_year: int
    commit_limit: Decimal
    pit_request: bool
    ytd_gross: Decimal
    entries: tuple[tuple[str, Decimal], ...]  # (entry_name, amount có dấu)


@dataclass(frozen=True)
class PayoutLine:
    partner: str
    gross: Decimal
    pit: Decimal
    net: Decimal
    pay_via: str
    entry_names: tuple[str, ...]
    note: str = ""


@dataclass
class PayoutPlan:
    lines: list[PayoutLine] = field(default_factory=list[PayoutLine])
    skipped: list[str] = field(default_factory=list[str])

    @property
    def total_gross(self) -> Decimal:
        return sum((x.gross for x in self.lines), ZERO)

    @property
    def total_pit(self) -> Decimal:
        return sum((x.pit for x in self.lines), ZERO)

    @property
    def total_net(self) -> Decimal:
        return sum((x.net for x in self.lines), ZERO)


def plan_payout(
    candidates: Sequence[PayoutCandidate], *, year: int, min_payout: Decimal, pit: PitParams,
) -> PayoutPlan:  # fmt: skip
    """Gom khoản chi chờ theo Partner. Dưới mức tối thiểu/âm: dồn kỳ sau. Khoá/chưa duyệt: bỏ qua."""
    plan = PayoutPlan()
    for c in sorted(candidates, key=lambda x: x.partner):
        if c.status != ACTIVE:
            plan.skipped.append(f"{c.partner}: hồ sơ {c.status}, chưa chi")
            continue
        gross = _vnd(sum((a for _, a in c.entries), ZERO))
        floor = max(min_payout, c.min_custom) if c.frequency == FREQ_MIN else min_payout
        if gross <= 0 or (c.partner_type == CTV and gross < floor):
            plan.skipped.append(f"{c.partner}: {gross} đ dưới mức {floor} đ hoặc âm, dồn kỳ sau")
            continue
        committed = c.commit_year == year
        note = ""
        if committed and c.commit_limit > 0 and c.ytd_gross + gross > c.commit_limit:
            committed, note = False, "Vượt thu nhập đã cam kết mẫu 08, khấu trừ lại"
        tax = pit_for(
            gross, pit, eligible=c.partner_type in PIT_TYPES, committed_form08=committed,
            requested=c.pit_request,
        )  # fmt: skip
        if c.partner_type == CTV and not c.has_bank:
            note = (note + "; " if note else "") + "Thiếu số tài khoản"
        via = "BANK" if c.partner_type == CTV else "PAYROLL"
        plan.lines.append(
            PayoutLine(
                c.partner, gross, tax, gross - tax, via, tuple(n for n, _ in c.entries), note
            )
        )
    assert_invariant(
        all(x.gross == x.pit + x.net and 0 <= x.pit <= x.gross for x in plan.lines),
        "payout.line_conserved",
    )
    assert_invariant(plan.total_gross == plan.total_pit + plan.total_net, "payout.batch_conserved")
    return plan


# ---------------------------------------------------------------- Phần giữ lại cuối tháng
def evaluate_hold(
    hold: Decimal, *, violation: bool, shares: int, enforce_shares: bool, min_shares: int,
    orders: int, returns: int, min_orders: int, max_return_pct: Decimal,
) -> tuple[Decimal, Decimal, list[str]]:  # fmt: skip
    """(release, forfeit, lý do). Vi phạm giá: mất 100%. Mỗi điều kiện chia sẻ/trả hàng không đạt: mất 50%."""
    if hold <= 0:
        return hold, ZERO, []
    if violation:
        return ZERO, hold, ["Vi phạm giá đã xác nhận: mất toàn bộ phần giữ lại"]
    lost = Decimal(0)
    reasons: list[str] = []
    if enforce_shares and shares < min_shares:
        lost += Decimal("0.5")
        reasons.append(f"Chỉ {shares}/{min_shares} lượt chia sẻ nội dung: mất 50%")
    if (
        orders
        and orders >= min_orders
        and Decimal(returns) * HUNDRED / Decimal(orders) >= max_return_pct
    ):
        lost += Decimal("0.5")
        reasons.append(f"Trả hàng {returns}/{orders} đơn (>= {max_return_pct}%): mất 50%")
    forfeit = _vnd(hold * min(lost, Decimal(1)))
    assert_invariant(0 <= forfeit <= hold, "hold.forfeit_bounds")
    return hold - forfeit, forfeit, reasons
