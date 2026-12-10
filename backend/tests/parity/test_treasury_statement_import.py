from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.treasury.domain import cashbook as cb
from vita_erp.modules.treasury.domain import statement_import as si
from vita_erp.modules.treasury.domain.xlsx_read import read_xlsx
from vita_erp.vita_core.errors import InvalidArgumentError

TODAY = date(2026, 12, 10)
HEAD = ["Ngày giao dịch", "Nội dung", "Số tham chiếu", "Ghi nợ", "Ghi có", "Số dư"]
MAP = {"date": 0, "description": 1, "reference": 2, "debit": 3, "credit": 4, "balance": 5}
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ENTITY = "<!DOCTYPE x [<!ENTITY e 'boom'>]>"


def _csv(rows: list[list[str]]) -> bytes:
    return ("\r\n".join(",".join(f'"{c}"' for c in r) for r in rows) + "\r\n").encode("utf-8-sig")


def _xlsx(rows: list[list[str]], *, dtd: bool = False) -> bytes:
    strings: list[str] = []
    xml_rows = ""
    for r, row in enumerate(rows, start=1):
        cells = ""
        for c, v in enumerate(row):
            strings.append(v)
            cells += f'<c r="{chr(65 + c)}{r}" t="s"><v>{len(strings) - 1}</v></c>'
        xml_rows += f'<row r="{r}">{cells}</row>'
    sheet = f'<?xml version="1.0"?><worksheet xmlns="{NS}"><sheetData>{xml_rows}</sheetData></worksheet>'
    items = "".join(f"<si><t>{s}</t></si>" for s in strings)
    head = ENTITY if dtd else ""
    sst_xml = f'<?xml version="1.0"?>{head}<sst xmlns="{NS}">{items}</sst>'
    wb = (
        f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", sst_xml)
    return buf.getvalue()


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("1.250.000", D(1250000)), ("1,250,000", D(1250000)), ("1.250.000,50", D("1250000.50")),
        ("1,250,000.50", D("1250000.50")), ("(500.000)", D(-500000)), ("500.000-", D(-500000)),
        ("-500000", D(-500000)), ("2.500.000 VND", D(2500000)), ("0", D(0)),
        ("", None), ("  ", None),
    ],
)  # fmt: skip
def test_parse_money(text: str, want: D | None) -> None:
    assert si.parse_money(text) == want


@pytest.mark.parametrize("bad", ["abc", "1e9", "NaN", "1,23456"])
def test_parse_money_rejects_garbage(bad: str) -> None:
    with pytest.raises(InvalidArgumentError):
        si.parse_money(bad)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("2026-12-09", date(2026, 12, 9)), ("09/12/2026", date(2026, 12, 9)),
        ("9-12-26", date(2026, 12, 9)), ("2026/12/09", date(2026, 12, 9)),
        ("09.12.2026 10:11", date(2026, 12, 9)),
    ],
)  # fmt: skip
def test_parse_date(text: str, want: date) -> None:
    assert si.parse_date(text) == want


@pytest.mark.parametrize("bad", ["31/02/2026", "hôm qua", "", "13/13/2026"])
def test_parse_date_rejects(bad: str) -> None:
    with pytest.raises(InvalidArgumentError):
        si.parse_date(bad)


def test_read_table_csv_finds_header_below_bank_preamble() -> None:
    blank = ["", "", "", "", "", ""]
    rows = [
        ["SAO KÊ TÀI KHOẢN", *blank[1:]], ["Chi nhánh HN", *blank[1:]], HEAD,
        ["09/12/2026", "Thu tiền hàng", "FT1", "", "1.000.000", "1.000.000"],
    ]  # fmt: skip
    t = si.read_table("sao-ke.csv", _csv(rows))
    assert list(t.headers) == HEAD and len(t.rows) == 1
    m = si.suggest_mapping(t.headers)
    assert m["date"] == 0 and m["debit"] == 3 and m["credit"] == 4 and m["balance"] == 5
    assert si.suggest_mode(m) == "SPLIT"


def test_read_table_xlsx_equals_csv() -> None:
    rows = [HEAD, ["09/12/2026", "Thu tiền hàng", "FT1", "", "1.000.000", "1.000.000"]]
    a = si.read_table("a.xlsx", _xlsx(rows))
    b = si.read_table("a.csv", _csv(rows))
    assert a.headers == b.headers and a.rows == b.rows


def test_xlsx_with_entity_declaration_rejected() -> None:
    with pytest.raises(InvalidArgumentError):
        read_xlsx(_xlsx([HEAD], dtd=True))


def test_not_a_zip_rejected() -> None:
    with pytest.raises(InvalidArgumentError):
        read_xlsx(b"not a zip at all")


def test_unsupported_extension_rejected() -> None:
    with pytest.raises(InvalidArgumentError):
        si.read_table("virus.exe", b"MZ")


def _prev(rows: list[list[str]], **kw: object) -> si.Preview:
    return si.preview_statement("KT1", rows, MAP, today=TODAY, **kw)  # type: ignore[arg-type]


ROWS = [
    ["09/12/2026", "Thu tiền khách A", "FT1", "", "1.000.000", "1.000.000"],
    ["09/12/2026", "Chi phí VP", "FT2", "300.000", "", "700.000"],
    ["", "", "", "", "", ""],
    ["xx", "Ngày sai", "FT3", "", "5.000", ""],
    ["10/12/2026", "Hai bên cùng có", "FT4", "10", "10", ""],
    ["31/12/2026", "Ngày tương lai", "FT5", "", "5", ""],
]


def test_preview_statuses_and_totals() -> None:
    p = _prev(ROWS)
    assert [ln.status for ln in p.lines] == [si.OK, si.OK, si.ERROR, si.ERROR, si.ERROR]
    assert (p.ok, p.errors, p.duplicates) == (2, 3, 0)
    assert p.total_in == D(1000000) and p.total_out == D(300000)
    assert p.date_from == date(2026, 12, 9) and p.date_to == date(2026, 12, 9)
    assert any("date" in e for e in p.lines[2].errors)
    assert any("both" in e for e in p.lines[3].errors)
    assert any("future" in e for e in p.lines[4].errors)


def test_reimport_marks_everything_duplicate_and_keys_are_stable() -> None:
    p1 = _prev(ROWS)
    keys = frozenset(ln.key for ln in p1.lines if ln.status == si.OK)
    p2 = _prev(ROWS, existing_keys=keys)
    assert (p2.ok, p2.duplicates) == (0, 2)
    assert {ln.key for ln in p2.lines} == {ln.key for ln in p1.lines}


def test_identical_lines_in_one_file_get_distinct_keys() -> None:
    row = ["09/12/2026", "Phí SMS", "", "11.000", "", ""]
    p = _prev([row, row, row])
    assert len({ln.key for ln in p.lines}) == 3 and p.ok == 3
    again = _prev([row, row, row], existing_keys=frozenset(ln.key for ln in p.lines))
    assert again.duplicates == 3


def test_key_ignores_case_diacritics_but_not_amount() -> None:
    a = si.line_key("B", date(2026, 1, 1), "IN", D(100), "Ref", "Thu tiền", 1)
    assert a == si.line_key("B", date(2026, 1, 1), "IN", D("100.00"), "ref", "thu tien", 1)
    assert a != si.line_key("B", date(2026, 1, 1), "IN", D(101), "Ref", "Thu tiền", 1)
    assert a != si.line_key("C", date(2026, 1, 1), "IN", D(100), "Ref", "Thu tiền", 1)


def test_signed_mode_and_positive_is_out() -> None:
    rows = [["09/12/2026", "Thu", "A", "+1.000", ""], ["09/12/2026", "Chi", "B", "-400", ""]]
    m = {"date": 0, "description": 1, "reference": 2, "amount": 3}
    p = si.preview_statement("KT1", rows, m, mode="SIGNED", today=TODAY)
    assert [ln.direction for ln in p.lines] == ["IN", "OUT"]
    q = si.preview_statement("KT1", rows, m, mode="SIGNED", positive_is="OUT", today=TODAY)
    assert [ln.direction for ln in q.lines] == ["OUT", "IN"]


def test_mapping_validation() -> None:
    with pytest.raises(InvalidArgumentError):
        si.validate_mapping({"date": None, "debit": 1, "credit": 2}, "SPLIT")
    with pytest.raises(InvalidArgumentError):
        si.validate_mapping({"date": 0, "debit": None, "credit": None}, "SPLIT")
    with pytest.raises(InvalidArgumentError):
        si.validate_mapping({"date": 0, "amount": None}, "SIGNED")
    with pytest.raises(InvalidArgumentError):
        _prev(ROWS * 300)  # > 1000 dòng


def test_balance_gap_is_a_warning_not_an_error() -> None:
    rows = [["09/12/2026", "Thu", "", "", "100", "100"], ["09/12/2026", "Thu", "", "", "50", "999"]]
    p = _prev(rows)
    assert p.ok == 2 and any("balance" in w for w in p.lines[1].warnings)


def test_plan_import_conserves_balance_and_orders_in_before_out() -> None:
    book = cb.open_book("KT1", D(100))
    plan = si.plan_import(book, _prev(ROWS))
    assert plan.opening == D(100) and plan.closing == D(100) + 1000000 - 300000
    assert [ln.direction for ln in plan.lines] == ["IN", "OUT"]
    assert len(plan.book.entries) == 2
    cb.assert_book(plan.book)


def test_plan_import_blocks_overdraw_without_partial_write() -> None:
    book = cb.open_book("KT1", D(0))
    p = _prev([["09/12/2026", "Chi quá tay", "", "500", "", ""]])
    with pytest.raises(Exception, match=r"."):
        si.plan_import(book, p)
    assert book.entries == ()  # sổ gốc bất biến


def test_plan_import_skips_duplicates_and_errors() -> None:
    p1 = _prev(ROWS)
    p2 = _prev(ROWS, existing_keys=frozenset(ln.key for ln in p1.lines if ln.status == si.OK))
    plan = si.plan_import(cb.open_book("KT1", D(0)), p2)
    assert plan.lines == () and plan.closing == D(0)


@settings(max_examples=60, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(1, 28), st.sampled_from(["IN", "OUT"]), st.integers(1, 5_000_000),
            st.sampled_from(["a", "b", ""]),
        ),
        min_size=1, max_size=25,
    ),
    st.integers(0, 10_000_000),
)  # fmt: skip
def test_property_import_conserves_balance_and_is_idempotent(
    items: list[tuple[int, str, int, str]], opening: int
) -> None:
    rows = [
        [f"{d:02d}/11/2026", f"GD {r}", r, str(a) if k == "OUT" else "", str(a) if k == "IN" else "", ""]
        for d, k, a, r in items
    ]  # fmt: skip
    book = cb.open_book("KT1", D(opening))
    p = _prev(rows)
    total_in = sum((D(a) for _, k, a, _ in items if k == "IN"), D(0))
    total_out = sum((D(a) for _, k, a, _ in items if k == "OUT"), D(0))
    assert p.ok == len(items) and p.total_in == total_in and p.total_out == total_out
    if D(opening) + total_in - total_out < 0:
        with pytest.raises(Exception, match=r"."):
            si.plan_import(book, p)
        return
    plan = si.plan_import(book, p)
    assert plan.closing == D(opening) + total_in - total_out
    again = _prev(rows, existing_keys=frozenset(ln.key for ln in p.lines))
    assert again.ok == 0 and again.duplicates == len(items)
