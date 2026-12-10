"""Job nền của mod_retail (scheduler_events). Mỗi job tự kiểm cờ module; module tắt thì không làm gì."""

from __future__ import annotations

from . import order_service, payout_service, subscription_service, voucher_service


def hourly() -> None:
    order_service.auto_cancel_job()


def daily() -> None:
    if not payout_service.module_enabled():
        return
    subscription_service.run_due(system=True)
    voucher_service.issue_birthday_vouchers(system=True)


def weekly_payout() -> None:
    payout_service.weekly_job()


def monthly_payout() -> None:
    payout_service.monthly_job()
