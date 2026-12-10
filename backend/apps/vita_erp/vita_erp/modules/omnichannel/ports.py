"""Port của mod_omnichannel (không import module khác). Null-object khi module đích tắt/chưa cấu hình."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol, cast

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.registry import effective_state

PAYMENT_TARGET_MODULE = "mod_treasury"
PAYMENT_FACTORY = "vita_erp.composition_omni:build_payment_links"


class CrmPort(Protocol):
    def ensure_lead(self, *, source: str, phone: str, name: str) -> str | None: ...


class NullCrm:
    def ensure_lead(self, *, source: str, phone: str, name: str) -> str | None:
        return None


class PaymentNotConfiguredError(VitaError):
    """Chưa có cổng thanh toán (module Quỹ tắt hoặc chưa đăng ký adapter): trả lỗi thật, không giả link."""

    code = "ERR_OMNI_PAYMENT_NOT_CONFIGURED"
    http_status = 503


@dataclass(frozen=True)
class PaymentLink:
    url: str
    order_code: str
    amount: Decimal
    expires_at: int = 0


class PaymentLinkPort(Protocol):
    def create_link(self, *, amount: Decimal, ref_doctype: str, ref_name: str) -> PaymentLink:
        """Tạo link thanh toán cho chứng từ; lỗi nhà cung cấp/thiếu khoá ném lỗi chuẩn (503)."""
        ...


class NullPaymentLinks:
    def create_link(self, *, amount: Decimal, ref_doctype: str, ref_name: str) -> PaymentLink:
        raise PaymentNotConfiguredError("Chưa cấu hình cổng thanh toán (module Quỹ/PayOS chưa bật)")


_factory: Callable[[], object] | None = None


def register_payment_links(factory: Callable[[], object]) -> None:
    global _factory
    _factory = factory


def reset_registry() -> None:
    global _factory
    _factory = None


def _default_factory() -> Callable[[], object] | None:
    mod, _, attr = PAYMENT_FACTORY.partition(":")
    try:
        fn: Any = getattr(importlib.import_module(mod), attr)
    except (ImportError, AttributeError):
        return None
    return cast(Callable[[], object], fn)


def payment_link_port(requested: Mapping[str, bool]) -> PaymentLinkPort:
    on = effective_state(requested).get(
        PAYMENT_TARGET_MODULE, bool(requested.get(PAYMENT_TARGET_MODULE))
    )
    factory = _factory or _default_factory()
    if on and factory is not None:
        return cast(PaymentLinkPort, factory())
    return NullPaymentLinks()
