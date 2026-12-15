"""Hộp thư: luật thuần cho cập nhật hồ sơ, gắn quảng cáo/bài đăng, link thanh toán, Ad Spend/CIR.

Không I/O, không import frappe. Tiền/tỷ lệ dùng Decimal (cấm float).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from vita_erp.vita_core.errors import InvalidArgumentError

from .adapters import CHANNELS, TEXT_MAX
from .inbox import normalize_phone

NAME_MAX = 140
NOTE_MAX = 500
_REF_RE = re.compile(r"^[A-Za-z0-9_.:-]{0,64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
AD_SPEND_SOURCES = ("MANUAL", "SYNC")
MONEY_MAX = Decimal("100000000000")  # 100 tỷ: chặn nhập nhầm
_CENT = Decimal("0.1")


@dataclass(frozen=True)
class ContactUpdate:
    """Những trường hồ sơ được phép đổi; `None` = giữ nguyên."""

    contact_name: str | None
    phone: str | None
    referral_code: str | None
    note: str | None


def clean_contact(
    contact_name: str | None = None,
    phone: str | None = None,
    referral_code: str | None = None,
    note: str | None = None,
) -> ContactUpdate:
    """Chuẩn hoá cập nhật hồ sơ. SĐT sai định dạng -> lỗi (không lưu rác); SĐT rỗng -> xoá."""
    name = None if contact_name is None else contact_name.strip()
    if name is not None and len(name) > NAME_MAX:
        raise InvalidArgumentError(f"Tên khách tối đa {NAME_MAX} ký tự")
    ph: str | None = None
    if phone is not None:
        raw = phone.strip()
        if raw == "":
            ph = ""
        else:
            norm = normalize_phone(raw)
            if norm is None:
                raise InvalidArgumentError("Số điện thoại không hợp lệ")
            ph = norm
    ref = None if referral_code is None else referral_code.strip()
    if ref is not None and not _REF_RE.match(ref):
        raise InvalidArgumentError("Mã giới thiệu chỉ gồm chữ, số và _ . : -")
    nt = None if note is None else note.strip()
    if nt is not None and len(nt) > NOTE_MAX:
        raise InvalidArgumentError(f"Ghi chú tối đa {NOTE_MAX} ký tự")
    if name is None and ph is None and ref is None and nt is None:
        raise InvalidArgumentError("Không có trường nào để cập nhật")
    return ContactUpdate(name, ph, ref, nt)


def clean_ref_id(value: str, what: str) -> str:
    """Mã quảng cáo/bài đăng gắn vào hội thoại; rỗng = bỏ gắn."""
    v = (value or "").strip()
    if v == "":
        return ""
    if not _ID_RE.match(v):
        raise InvalidArgumentError(f"{what} không hợp lệ")
    return v


def money(raw: Any, what: str = "Số tiền") -> Decimal:
    try:
        d = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        raise InvalidArgumentError(f"{what} không hợp lệ") from None
    if not d.is_finite() or d < 0 or d > MONEY_MAX:
        raise InvalidArgumentError(f"{what} ngoài phạm vi")
    return d.quantize(Decimal("1"), rounding=ROUND_HALF_UP)  # VND: số nguyên


def payment_text(amount: Decimal, url: str, order_ref: str = "") -> str:
    """Nội dung tin gửi khách kèm link thanh toán. Chỉ nhận URL https."""
    if not url.startswith("https://") or any(c.isspace() for c in url):
        raise InvalidArgumentError("Link thanh toán không hợp lệ")
    amt = f"{int(amount):,}".replace(",", ".")
    ref = f" cho {order_ref}" if order_ref else ""
    text = f"Anh/chị vui lòng thanh toán {amt} VND{ref} qua link: {url}"
    return text[:TEXT_MAX]


def cir(spend: Decimal, revenue: Decimal) -> Decimal | None:
    """CIR% = chi quảng cáo / doanh thu x 100 (1 chữ số thập phân). Doanh thu 0 -> None."""
    if revenue <= 0:
        return None
    return (spend * 100 / revenue).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class AdSpendRow:
    spend_date: date
    channel: str
    campaign_id: str
    campaign_name: str
    spend: Decimal
    impressions: int
    clicks: int
    leads: int
    orders: int
    revenue: Decimal
    source: str = "MANUAL"


def _count(raw: Any, what: str) -> int:
    try:
        n = int(str(raw if raw not in (None, "") else 0))
    except ValueError:
        raise InvalidArgumentError(f"{what} không hợp lệ") from None
    if n < 0 or n > 10**9:
        raise InvalidArgumentError(f"{what} ngoài phạm vi")
    return n


def clean_ad_spend(data: Mapping[str, Any], source: str = "MANUAL") -> AdSpendRow:
    if source not in AD_SPEND_SOURCES:
        raise InvalidArgumentError("Nguồn không hợp lệ")
    try:
        d = date.fromisoformat(str(data.get("spend_date", ""))[:10])
    except ValueError:
        raise InvalidArgumentError("Ngày chi không hợp lệ") from None
    channel = str(data.get("channel", "")).strip()
    if channel not in CHANNELS:
        raise InvalidArgumentError("Kênh không hợp lệ")
    cid = clean_ref_id(str(data.get("campaign_id", "")), "Mã chiến dịch")
    if cid == "":
        raise InvalidArgumentError("Mã chiến dịch bắt buộc")
    cname = str(data.get("campaign_name", "")).strip()[:NAME_MAX]
    return AdSpendRow(
        d,
        channel,
        cid,
        cname,
        money(data.get("spend", 0), "Chi phí"),
        _count(data.get("impressions"), "Lượt hiển thị"),
        _count(data.get("clicks"), "Lượt nhấp"),
        _count(data.get("leads"), "Số lead"),
        _count(data.get("orders"), "Số đơn"),
        money(data.get("revenue", 0), "Doanh thu"),
        source,
    )


@dataclass(frozen=True)
class CampaignTotal:
    channel: str
    campaign_id: str
    campaign_name: str
    spend: Decimal
    impressions: int
    clicks: int
    leads: int
    orders: int
    revenue: Decimal
    cir_pct: Decimal | None
    cpl: Decimal | None  # chi phí / lead (VND, làm tròn)


def summarize(rows: Iterable[AdSpendRow]) -> tuple[CampaignTotal, ...]:
    """Gộp theo (kênh, chiến dịch); sắp theo chi phí giảm dần."""
    acc: dict[tuple[str, str], list[Any]] = {}
    for r in rows:
        a = acc.setdefault(
            (r.channel, r.campaign_id), [r.campaign_name, Decimal(0), 0, 0, 0, 0, Decimal(0)]
        )
        if r.campaign_name:
            a[0] = r.campaign_name
        a[1] += r.spend
        a[2] += r.impressions
        a[3] += r.clicks
        a[4] += r.leads
        a[5] += r.orders
        a[6] += r.revenue
    out = [
        CampaignTotal(
            ch,
            cid,
            a[0],
            a[1],
            a[2],
            a[3],
            a[4],
            a[5],
            a[6],
            cir(a[1], a[6]),
            (a[1] / a[4]).quantize(Decimal("1"), rounding=ROUND_HALF_UP) if a[4] else None,
        )
        for (ch, cid), a in acc.items()
    ]
    return tuple(sorted(out, key=lambda t: (-t.spend, t.campaign_id)))


def clean_channel_account(data: Mapping[str, Any]) -> dict[str, Any]:
    """Tài khoản kênh: KHÔNG nhận token (khoá nằm ở cấu hình tích hợp/ENV), chỉ định danh + bật/tắt."""
    channel = str(data.get("channel", "")).strip()
    if channel not in CHANNELS:
        raise InvalidArgumentError("Kênh không hợp lệ")
    acc = clean_ref_id(str(data.get("account_id", "")), "Mã tài khoản")
    if acc == "":
        raise InvalidArgumentError("Mã tài khoản bắt buộc")
    return {
        "channel": channel,
        "account_id": acc,
        "display_name": str(data.get("display_name", "")).strip()[:NAME_MAX],
        "enabled": 1 if str(data.get("enabled", "1")) not in ("0", "False", "false", "") else 0,
        "note": str(data.get("note", "")).strip()[:NOTE_MAX],
    }


LEAD_SOURCE_BY_CHANNEL: dict[str, str] = {
    "zalo": "Zalo",
    "facebook": "Facebook Ads",
    "webchat": "Webchat",
    "telephony": "Khác",
}  # nhãn khớp `crm.domain.lead.LEAD_SOURCES` (không import module khác)


def lead_source(channel: str) -> str:
    """Nguồn lead theo kênh chat; kênh lạ -> 'Khác'."""
    return LEAD_SOURCE_BY_CHANNEL.get(channel.lower(), "Khác")
