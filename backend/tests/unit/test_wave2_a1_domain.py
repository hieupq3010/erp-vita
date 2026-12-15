"""Luật thuần của thông báo nội bộ (A-174) và đề nghị ngoại lệ (A-172)."""

from __future__ import annotations

import pytest
from vita_erp.modules.approvals.domain import ticket_types as tt
from vita_erp.modules.hrm_comp.domain import announcement as an
from vita_erp.vita_core.errors import ApprovalError


def test_audience_blank_is_everyone() -> None:
    assert an.is_audience("", ["Kế toán"])
    assert an.is_audience("  ", [])


def test_audience_needs_matching_position() -> None:
    assert an.is_audience("Kế toán", ["Kế toán", "Nhân viên"])
    assert not an.is_audience("Kế toán", ["Nhân viên"])


def test_title_and_body_validation() -> None:
    assert an.clean_title("  Lịch   nghỉ  Tết ") == "Lịch nghỉ Tết"
    assert len(an.clean_title("x" * 500)) == an.MAX_TITLE
    with pytest.raises(ValueError):
        an.clean_title("   ")
    with pytest.raises(ValueError):
        an.clean_body("")
    with pytest.raises(ValueError):
        an.clean_body("y" * (an.MAX_BODY + 1))


def test_percent_edges() -> None:
    assert an.percent(0, 0) == 100
    assert an.percent(1, 3) == 33
    assert an.percent(9, 3) == 100


def test_exception_clean_ok_and_trims() -> None:
    out = tt.clean_exception(
        "Giá khác hợp đồng", "Vita Sales Quotation", " Q-1 ", " giảm 5% ", " khách lớn "
    )
    assert out == ("Giá khác hợp đồng", "Vita Sales Quotation", "Q-1", "giảm 5%", "khách lớn")


@pytest.mark.parametrize(
    "args",
    [
        ("Không có loại này", "Vita Sales Quotation", "Q", "abc", "abc"),
        ("Khác", "", "Q", "abc", "abc"),
        ("Khác", "Vita Sales Quotation", "", "abc", "abc"),
        ("Khác", "Vita Sales Quotation", "Q", "ab", "abc"),
        ("Khác", "Vita Sales Quotation", "Q", "abc", ""),
    ],
)
def test_exception_clean_rejects(args: tuple[str, str, str, str, str]) -> None:
    with pytest.raises(ApprovalError):
        tt.clean_exception(*args)


def test_exception_type_is_ref_rule() -> None:
    assert "Vita Exception Request" in tt.REF_RULES
