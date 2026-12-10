"""Gap J: luật thuần của Hộp thư (hồ sơ, link thanh toán, Ad Spend/CIR, kênh) và Tri thức nội bộ."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from vita_erp.modules.collab.domain import knowledge as kn
from vita_erp.modules.omnichannel.domain import inbox_ops as ops
from vita_erp.vita_core.errors import InvalidArgumentError

# ------------------------------------------------------------ hồ sơ / gắn nguồn


def test_clean_contact_normalises_and_keeps_none() -> None:
    u = ops.clean_contact(contact_name="  Chị Mai ", phone="+84 905-111-222")
    assert (u.contact_name, u.phone, u.referral_code, u.note) == (
        "Chị Mai",
        "0905111222",
        None,
        None,
    )
    assert ops.clean_contact(phone="").phone == ""  # xoá SĐT


@pytest.mark.parametrize(
    "kw",
    [
        {"phone": "12345"},
        {"referral_code": "a b"},
        {"contact_name": "x" * 141},
        {"note": "n" * 501},
        {},
    ],
)
def test_clean_contact_rejects(kw: dict[str, str]) -> None:
    with pytest.raises(InvalidArgumentError):
        ops.clean_contact(**kw)


def test_ref_id() -> None:
    assert ops.clean_ref_id("", "x") == ""
    assert ops.clean_ref_id(" ad_1:2 ", "x") == "ad_1:2"
    with pytest.raises(InvalidArgumentError):
        ops.clean_ref_id("a/b", "x")


# ------------------------------------------------------------ link thanh toán


def test_money_integer_vnd_and_bounds() -> None:
    assert ops.money("1500000.4") == Decimal("1500000")
    for bad in ("-1", "abc", "NaN", "1e20"):
        with pytest.raises(InvalidArgumentError):
            ops.money(bad)


def test_payment_text_requires_https_and_formats() -> None:
    t = ops.payment_text(Decimal(1500000), "https://pay.example/x", "SO-1")
    assert "1.500.000 VND cho SO-1" in t and t.endswith("https://pay.example/x")
    with pytest.raises(InvalidArgumentError):
        ops.payment_text(Decimal(1), "http://pay.example/x")
    with pytest.raises(InvalidArgumentError):
        ops.payment_text(Decimal(1), "https://pay.example/x y")


# ------------------------------------------------------------ Ad Spend / CIR


def _row(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "spend_date": "2026-12-01", "channel": "fb_ads", "campaign_id": "C1", "campaign_name": "Tết",
        "spend": "1000000", "impressions": 1000, "clicks": 50, "leads": 4, "orders": 2, "revenue": "5000000",
    }  # fmt: skip
    return {**base, **kw}


def test_cir_rounding_and_zero_revenue() -> None:
    assert ops.cir(Decimal(1000000), Decimal(5000000)) == Decimal("20.0")
    assert ops.cir(Decimal(1), Decimal(3)) == Decimal("33.3")
    assert ops.cir(Decimal(1), Decimal(0)) is None


def test_clean_ad_spend_validates() -> None:
    r = ops.clean_ad_spend(_row())
    assert r.spend_date == date(2026, 12, 1) and r.spend == Decimal(1000000)
    for bad in (
        {"channel": "tiktok"},
        {"spend": "-5"},
        {"campaign_id": ""},
        {"spend_date": "x"},
        {"clicks": "-1"},
    ):
        with pytest.raises(InvalidArgumentError):
            ops.clean_ad_spend(_row(**bad))


def test_summarize_groups_and_sorts_by_spend() -> None:
    rows = [
        ops.clean_ad_spend(_row(spend_date="2026-12-01")),
        ops.clean_ad_spend(_row(spend_date="2026-12-02", spend="500000", revenue="0", leads=0)),
        ops.clean_ad_spend(_row(campaign_id="C2", spend="9000000", revenue="1000000", leads=0)),
    ]
    out = ops.summarize(rows)
    assert [t.campaign_id for t in out] == ["C2", "C1"]
    c1 = out[1]
    assert c1.spend == Decimal(1500000) and c1.revenue == Decimal(5000000)
    assert c1.cir_pct == Decimal("30.0") and c1.cpl == Decimal(375000)
    assert out[0].cpl is None  # 0 lead


def test_channel_account_has_no_token_field() -> None:
    c = ops.clean_channel_account(
        {"channel": "zalo", "account_id": "oa-1", "access_token": "SECRET", "enabled": "0"}
    )
    assert "access_token" not in c and c["enabled"] == 0
    with pytest.raises(InvalidArgumentError):
        ops.clean_channel_account({"channel": "sms", "account_id": "x"})


# ------------------------------------------------------------ Tri thức


def test_slug_and_unique() -> None:
    assert kn.slugify("Quy trình đổi trả hàng!") == "quy-trinh-doi-tra-hang"
    assert kn.unique_slug("Đổi trả", {"doi-tra", "doi-tra-2"}) == "doi-tra-3"
    with pytest.raises(InvalidArgumentError):
        kn.slugify("!!!")


def test_lifecycle_cannot_skip_review() -> None:
    assert kn.next_status("submit", kn.DRAFT) == kn.PENDING
    assert kn.next_status("approve", kn.PENDING) == kn.PUBLISHED
    assert kn.next_status("reject", kn.PENDING) == kn.REJECTED
    assert kn.next_status("submit", kn.REJECTED) == kn.PENDING
    for action, cur in (
        ("approve", kn.DRAFT),
        ("approve", kn.PUBLISHED),
        ("archive", kn.DRAFT),
        ("submit", kn.PENDING),
    ):
        with pytest.raises(InvalidArgumentError):
            kn.next_status(action, cur)


def test_reviewer_independent_and_reject_note() -> None:
    with pytest.raises(InvalidArgumentError):
        kn.require_independent_reviewer("a@x", "a@x", "b@x")
    with pytest.raises(InvalidArgumentError):
        kn.require_independent_reviewer("b@x", "a@x", "b@x")
    kn.require_independent_reviewer("c@x", "a@x", "b@x")
    with pytest.raises(InvalidArgumentError):
        kn.require_reject_note("  ")
    assert kn.publish_flags(True) == (1, "public") and kn.publish_flags(False) == (0, "internal")


def test_search_diacritics_and_ranking() -> None:
    items = [
        kn.Article("1", "Bảo quản găng tay", "Nơi khô ráo", "sản phẩm"),
        kn.Article("2", "Đổi trả", "găng tay hỏng trong 7 ngày", ""),
        kn.Article("3", "Khác", "không liên quan", ""),
    ]
    assert [a.name for a in kn.search(items, "gang tay")] == [
        "1",
        "2",
    ]  # tiêu đề xếp trước nội dung
    assert len(kn.search(items, "")) == 3
    assert kn.search(items, "", status="published") == ()
    with pytest.raises(InvalidArgumentError):
        kn.clean_draft(" ", "x")
    with pytest.raises(InvalidArgumentError):
        kn.clean_draft("t", "x" * (kn.BODY_MAX + 1))
