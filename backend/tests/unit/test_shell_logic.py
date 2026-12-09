"""Logic thuần của Shell (tìm kiếm, ghim, menu, mật khẩu, hồ sơ) và xoá mềm CRM."""

from __future__ import annotations

import pytest
from vita_erp.modules.crm.domain import trash as tr
from vita_erp.vita_core import shell_logic as sl
from vita_erp.vita_core.errors import InvalidArgumentError


def test_clean_query_requires_two_chars_and_collapses_spaces() -> None:
    assert sl.clean_query("  bệnh   viện ") == "bệnh viện"
    with pytest.raises(InvalidArgumentError):
        sl.clean_query(" a ")
    assert len(sl.clean_query("x" * 500)) == sl.MAX_QUERY


def test_escape_like_neutralises_wildcards() -> None:
    assert sl.escape_like("50%_a\\") == "50\\%\\_a\\\\"


def test_rank_hits_exact_then_prefix_then_contains_stable() -> None:
    hits = [
        {"title": "Công ty ABC Pharma", "id": 1},
        {"title": "ABC", "id": 2},
        {"title": "ABC Medical", "id": 3},
        {"title": "ABC Medical", "id": 4},
    ]
    assert [h["id"] for h in sl.rank_hits("abc", hits)] == [2, 3, 4, 1]


def test_normalize_pins_dedupe_limit_and_validate() -> None:
    pins = ["hrm", "hrm", "Bad Id", "sales", "x" * 50]
    assert sl.normalize_pins(pins) == ["hrm", "sales"]
    assert sl.normalize_pins(["hrm", "sales"], ["sales"]) == ["sales"]
    many = [f"app{i}" for i in range(30)]
    assert len(sl.normalize_pins(many)) == sl.MAX_PINS


def test_validate_menu_rejects_foreign_routes_and_duplicates() -> None:
    items, pins = sl.validate_menu(
        [{"route": "/vita/crm", "hidden": True}, {"route": "/vita/sales"}],
        ["/vita/crm", "/vita/crm", "http://evil", "/vita/sales"],
    )
    assert items == [
        {"route": "/vita/crm", "hidden": True},
        {"route": "/vita/sales", "hidden": False},
    ]
    assert pins == ["/vita/crm", "/vita/sales"]
    for bad in ("/admin", "//vita/x", "/vita/../etc", "javascript:alert(1)"):
        with pytest.raises(InvalidArgumentError):
            sl.validate_menu([{"route": bad}], [])
    with pytest.raises(InvalidArgumentError):
        sl.validate_menu([{"route": "/vita/a"}, {"route": "/vita/a"}], [])
    with pytest.raises(InvalidArgumentError):
        sl.validate_menu([{"route": f"/vita/m{i}"} for i in range(sl.MAX_MENU_ITEMS + 1)], [])


def test_password_policy() -> None:
    assert sl.password_problem("Abcdef12345", "old", "a@b.vn") is None
    assert sl.password_problem("short1", "old", "a@b.vn") is not None
    assert sl.password_problem("Abcdef12345", "Abcdef12345", "a@b.vn") is not None
    assert sl.password_problem("hieu12345678", "old", "hieu@b.vn") is not None
    assert sl.password_problem("1234567890123", "old", "a@b.vn") is not None


def test_clean_profile() -> None:
    assert sl.clean_profile({"mobile_no": "+84 (90) 123-4567", "bio": "  xin  chào "}) == {
        "mobile_no": "+84901234567",
        "bio": "xin chào",
    }
    with pytest.raises(InvalidArgumentError):
        sl.clean_profile({"mobile_no": "abc"})


def test_trash_rules() -> None:
    assert tr.clean_reason("  Trùng   khách ") == "Trùng khách"
    with pytest.raises(InvalidArgumentError):
        tr.clean_reason(" a ")
    with pytest.raises(InvalidArgumentError):
        tr.check_deal_deletable("Won")
    tr.check_deal_deletable("Open")
    assert tr.normalize_kind("zzz") == "all" and tr.normalize_kind("deal") == "deal"
    assert tr.is_live({"is_deleted": 0}) and tr.is_live({}) and not tr.is_live({"is_deleted": 1})
