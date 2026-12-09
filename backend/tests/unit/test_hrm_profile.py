"""Hồ sơ nhân viên: kiểm tra dữ liệu admin sửa và danh sách vị trí."""

from __future__ import annotations

import pytest
from vita_erp.modules.hrm.domain import profile as pf
from vita_erp.vita_core.errors import InvalidArgumentError


def test_clean_edit_normalizes() -> None:
    e = pf.clean_edit("  Nguyễn   Văn  A ", " Kế toán trưởng ", " +84 912 345 678 ")
    assert (e.employee_name, e.designation, e.cell_number) == (
        "Nguyễn Văn A",
        "Kế toán trưởng",
        "+84 912 345 678",
    )


@pytest.mark.parametrize(
    ("name", "desig", "phone"),
    [
        ("", "KT", ""),
        ("   ", "KT", ""),
        ("A", "", ""),
        ("A", "KT", "abc"),
        ("A", "KT", "123"),
        ("x" * 141, "KT", ""),
    ],
)
def test_clean_edit_rejects(name: str, desig: str, phone: str) -> None:
    with pytest.raises(InvalidArgumentError):
        pf.clean_edit(name, desig, phone)


def test_empty_phone_allowed() -> None:
    assert pf.clean_edit("A", "KT", "").cell_number == ""


def test_changed_fields_only_diffs() -> None:
    new = pf.clean_edit("A", "KT", "0912345678")
    assert pf.changed_fields(
        {"employee_name": "A", "designation": "KT", "cell_number": None or ""}, new
    ) == {"cell_number": ("", "0912345678")}
    assert (
        pf.changed_fields(
            {"employee_name": "A", "designation": "KT", "cell_number": "0912345678"}, new
        )
        == {}
    )


def test_position_options_primary_first_and_active_flag() -> None:
    opts = pf.position_options("Sales", ["Mentor", "Sales", ""], "Mentor")
    assert [o["designation"] for o in opts] == ["Sales", "Mentor"]
    assert [o["active"] for o in opts] == [False, True]
    assert pf.position_options("Sales", [], None) == [
        {"designation": "Sales", "primary": True, "active": False}
    ]
