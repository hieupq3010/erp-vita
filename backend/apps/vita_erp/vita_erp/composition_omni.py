"""Composition root của mod_omnichannel: nối cổng link thanh toán với dịch vụ PayOS của mod_treasury.

Chỉ file này (ngoài modules/) được biết cả hai module; `modules.omnichannel.ports` nạp bằng importlib.
"""

from __future__ import annotations

from decimal import Decimal

from vita_erp.modules.omnichannel.ports import PaymentLink, PaymentLinkPort


class _TreasuryPaymentLinks:
    def create_link(self, *, amount: Decimal, ref_doctype: str, ref_name: str) -> PaymentLink:
        from vita_erp.modules.treasury.services import treasury_service as ts

        res = ts.payos_create_link(str(amount), "0", ref_doctype, ref_name)
        return PaymentLink(
            url=str(res.get("checkout_url") or ""),
            order_code=str(res.get("order_code") or ""),
            amount=Decimal(str(res.get("amount") or amount)),
            expires_at=int(res.get("expires_at") or 0),
        )


def build_payment_links() -> PaymentLinkPort:
    return _TreasuryPaymentLinks()
