# ruff: noqa: E501
"""State machine hóa đơn + audit log mỗi thao tác. Hàm thuần: nhận Invoice + Provider, trả Invoice mới + log."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Final

from vita_erp.vita_core.errors import InvalidArgumentError, VitaError

from .provider import EInvoiceProvider, ProviderError, ProviderResult

DRAFT: Final = "DRAFT"
ISSUED: Final = "ISSUED"
ADJUSTED: Final = "ADJUSTED"
REPLACED: Final = "REPLACED"
CANCELLED: Final = "CANCELLED"
ERROR: Final = "ERROR"

# thao tác -> (trạng thái nguồn hợp lệ, trạng thái đích)
TRANSITIONS: Final[dict[str, tuple[frozenset[str], str]]] = {
    "issue": (frozenset({DRAFT, ERROR}), ISSUED),
    "adjust": (frozenset({ISSUED, ADJUSTED}), ADJUSTED),
    "replace": (frozenset({ISSUED, ADJUSTED}), REPLACED),
    "cancel": (frozenset({ISSUED, ADJUSTED, ERROR, DRAFT}), CANCELLED),
}
TERMINAL: Final = frozenset({REPLACED, CANCELLED})


class InvalidTransitionError(VitaError):
    code = "ERR_EINVOICE_STATE"
    http_status = 409


@dataclass(frozen=True)
class LogEntry:
    action: str
    from_status: str
    to_status: str
    actor: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Invoice:
    source_doc: str
    status: str = DRAFT
    provider_invoice_id: str = ""
    series: str = ""
    number: str = ""
    lookup_code: str = ""
    error: str = ""
    adjustments: int = 0
    replaced_by: str = ""
    log: tuple[LogEntry, ...] = field(default_factory=lambda: tuple[LogEntry, ...]())


def can(inv: Invoice, action: str) -> bool:
    spec = TRANSITIONS.get(action)
    return spec is not None and inv.status in spec[0]


def _apply(
    inv: Invoice, action: str, actor: str, result: ProviderResult | None, err: str
) -> Invoice:
    to = (
        TRANSITIONS[action][1] if result is not None else ERROR if action == "issue" else inv.status
    )
    entry = LogEntry(action, inv.status, to, actor, result is not None, err)
    base = replace(inv, status=to, log=(*inv.log, entry), error=err)
    if result is None:
        return base
    if (
        action == "replace"
    ):  # hóa đơn cũ giữ nguyên định danh; chỉ ghi liên kết sang hóa đơn thay thế
        return replace(base, replaced_by=result.invoice_id)
    return replace(
        base,
        provider_invoice_id=result.invoice_id or inv.provider_invoice_id,
        series=result.series or inv.series,
        number=result.number or inv.number,
        lookup_code=result.lookup_code or inv.lookup_code,
        adjustments=inv.adjustments + (1 if action == "adjust" else 0),
    )


def _guard(inv: Invoice, action: str) -> None:
    if inv.status in TERMINAL:
        raise InvalidTransitionError(f"{action}: invoice is {inv.status}")
    if not can(inv, action):
        raise InvalidTransitionError(f"{action} not allowed from {inv.status}")


def issue(
    inv: Invoice, provider: EInvoiceProvider, payload: dict[str, str], actor: str, idem: str
) -> Invoice:
    """Đã có provider_invoice_id -> chỉ refresh (tra cứu), KHÔNG tạo hóa đơn trùng."""
    if inv.status in TERMINAL:
        _guard(inv, "issue")
    if inv.provider_invoice_id and inv.status != DRAFT:
        return inv
    _guard(inv, "issue")
    try:
        if inv.provider_invoice_id:  # DRAFT nhưng đã có id từ lần gửi trước
            res = provider.lookup(inv.provider_invoice_id)
        else:
            res = provider.issue(payload, idem)
    except ProviderError as e:
        return _apply(inv, "issue", actor, None, str(e)[:300])
    return _apply(inv, "issue", actor, res, "")


def adjust(
    inv: Invoice, provider: EInvoiceProvider, payload: dict[str, str], actor: str, idem: str
) -> Invoice:
    _guard(inv, "adjust")
    if not inv.provider_invoice_id:
        raise InvalidArgumentError("invoice has no provider id")
    try:
        res = provider.adjust(inv.provider_invoice_id, payload, idem)
    except ProviderError as e:
        return replace(
            inv,
            error=str(e)[:300],
            log=(*inv.log, LogEntry("adjust", inv.status, inv.status, actor, False, str(e)[:300])),
        )
    return _apply(inv, "adjust", actor, res, "")


def replace_invoice(
    inv: Invoice, provider: EInvoiceProvider, payload: dict[str, str], actor: str, idem: str
) -> Invoice:
    _guard(inv, "replace")
    try:
        res = provider.replace(inv.provider_invoice_id, payload, idem)
    except ProviderError as e:
        return replace(
            inv,
            error=str(e)[:300],
            log=(*inv.log, LogEntry("replace", inv.status, inv.status, actor, False, str(e)[:300])),
        )
    return _apply(inv, "replace", actor, res, "")


def cancel(
    inv: Invoice, provider: EInvoiceProvider, reason: str, cancel_date: str, actor: str
) -> Invoice:
    """Hủy cần lý do (errAnnouceReason) và ngày hủy (cancelDate)."""
    if not reason.strip() or not cancel_date.strip():
        raise InvalidArgumentError("reason and cancel_date required")
    _guard(inv, "cancel")
    if inv.provider_invoice_id:
        try:
            res = provider.cancel(inv.provider_invoice_id, reason.strip(), cancel_date)
        except ProviderError as e:
            return replace(
                inv,
                error=str(e)[:300],
                log=(
                    *inv.log,
                    LogEntry("cancel", inv.status, inv.status, actor, False, str(e)[:300]),
                ),
            )
    else:
        res = ProviderResult("", "", "", "")
    return _apply(inv, "cancel", actor, res, "")
