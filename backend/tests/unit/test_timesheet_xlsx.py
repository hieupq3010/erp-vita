"""Xuất XLSX bảng công: gói OOXML hợp lệ, khổ ngang, cuối tuần xám, dòng Cộng, khung ký."""

from __future__ import annotations

import io
import zipfile
from xml.dom import minidom

from vita_erp.modules.hrm_comp.domain.xlsx_export import build_xlsx, col_letter

HEADER = ["STT", "Mã NV", "Họ tên", "Phòng", "1", "2", "Tổng"]


def _zip(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def test_col_letters() -> None:
    assert [col_letter(i) for i in (0, 25, 26, 27, 51, 52)] == ["A", "Z", "AA", "AB", "AZ", "BA"]


def test_package_is_valid_xml_and_landscape() -> None:
    data = build_xlsx(
        "Bảng công 12/2026",
        HEADER,
        [["1", "E1", "An & Bình", "KD", "1", "", "1"]],
        ["", "", "Cộng", "", "1", "", "1"],
        [5],
        ["Người lập", "KTT", "TGĐ"],
    )
    z = _zip(data)
    assert z.testzip() is None
    for n in z.namelist():
        minidom.parseString(z.read(n))  # noqa: S318  # mọi phần phải là XML hợp lệ
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert 'orientation="landscape"' in sheet
    assert "An &amp; Bình" in sheet  # escape
    assert "Cộng" in sheet and "Người lập" in sheet and "TGĐ" in sheet


def test_numbers_stay_numeric_and_weekend_is_grey() -> None:
    data = build_xlsx(
        "t",
        HEADER,
        [["1", "E1", "An", "KD", "1", "0.5", "1.5"]],
        ["", "", "Cộng", "", "1", "0.5", "1.5"],
        [5],
        ["a"],
    )
    sheet = _zip(data).read("xl/worksheets/sheet1.xml").decode()
    assert '<c r="E4" s="0"><v>1</v></c>' in sheet  # số
    assert '<c r="F4" s="2"><v>0.5</v></c>' in sheet  # cột 5 là cuối tuần -> kiểu xám
    assert '<c r="B4" s="0" t="inlineStr">' in sheet  # mã NV là chuỗi


def test_portrait_when_requested() -> None:
    sheet = (
        _zip(build_xlsx("t", HEADER, [], ["", "", "", "", "", "", ""], [], [], landscape=False))
        .read("xl/worksheets/sheet1.xml")
        .decode()
    )
    assert 'orientation="portrait"' in sheet
