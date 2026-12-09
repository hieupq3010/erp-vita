# ruff: noqa: E501
"""Export sạch: CSV (chuỗi) và xlsx tối giản (zipfile + XML, không phụ thuộc thư viện nặng).

Chống CSV/Excel formula injection: ô chuỗi bắt đầu bằng = + - @ (không phải số) được thêm dấu nháy đơn.
"""

from __future__ import annotations

import csv
import io
import zipfile
from decimal import Decimal
from xml.sax.saxutils import escape

from .reports import Cell, Report

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def _safe_text(value: str) -> str:
    return "'" + value if value.startswith(_DANGEROUS) else value


def to_rows(report: Report, *, totals_first: bool = True) -> list[list[Cell]]:
    """Bảng dữ liệu thuần: tiêu đề cột, rồi dòng tổng (đặt trên cùng như UI) và các dòng."""
    body: list[list[Cell]] = [list(r) for r in report.rows]
    totals: list[list[Cell]] = [list(report.totals)] if report.totals else []
    return [list(report.columns), *(totals + body if totals_first else body + totals)]


def _csv_cell(c: Cell) -> str:
    return format(c, "f") if isinstance(c, Decimal) else _safe_text(c)


def to_csv(report: Report) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for row in to_rows(report):
        w.writerow([_csv_cell(c) for c in row])
    return buf.getvalue()


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def to_xlsx(report: Report) -> bytes:
    """Một sheet; số là số (Decimal giữ nguyên chữ số), chuỗi là inlineStr đã escape."""
    rows_xml: list[str] = []
    for ri, row in enumerate(to_rows(report), start=1):
        cells: list[str] = []
        for ci, c in enumerate(row):
            ref = f"{_col(ci)}{ri}"
            if isinstance(c, Decimal):
                cells.append(f'<c r="{ref}"><v>{format(c, "f")}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{escape(_safe_text(c))}</t></is></c>'
                )
        rows_xml.append(f'<row r="{ri}">{"".join(cells)}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>'
    )
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet,
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return out.getvalue()
