# ruff: noqa: E501
"""Ghi bảng công ra XLSX bằng OOXML thuần (zipfile): khổ ngang, cột cuối tuần xám, dòng Cộng, khung ký."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

_CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)
_WB = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="Bang cong" sheetId="1" r:id="rId1"/></sheets></workbook>'
)
_WB_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    "</Relationships>"
)
# Kiểu: 0 thường, 1 đậm, 2 xám (cuối tuần), 3 đậm + viền (tiêu đề), 4 giữa
_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="2"><font><sz val="10"/><name val="Arial"/></font><font><b/><sz val="10"/><name val="Arial"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/></patternFill></fill></fills>'
    '<borders count="2"><border/><border><left style="thin"/><right style="thin"/><top style="thin"/><bottom style="thin"/></border></borders>'
    '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="5"><xf fontId="0" fillId="0" borderId="1"/><xf fontId="1" fillId="0" borderId="1"/>'
    '<xf fontId="0" fillId="2" borderId="1"/><xf fontId="1" fillId="2" borderId="1"/>'
    '<xf fontId="1" fillId="0" borderId="0"><alignment horizontal="center"/></xf></cellXfs>'
    "</styleSheet>"
)


def col_letter(i: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    n = i + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, v: str, style: int, numeric: bool) -> str:
    if numeric and v != "":
        return f'<c r="{ref}" s="{style}"><v>{v}</v></c>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'


def _num(v: str) -> bool:
    try:
        Decimal(v)
    except InvalidOperation:
        return False
    return v != ""


def build_xlsx(
    title: str,
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    total_row: Sequence[str],
    weekend_columns: Sequence[int],
    signatures: Sequence[str],
    landscape: bool = True,
    number_from_col: int = 4,
) -> bytes:
    """Trả nội dung .xlsx. Số giữ dạng số để cột Tổng/Cộng cộng được trong Excel."""
    wk = set(weekend_columns)
    out: list[str] = []
    r = 1
    out.append(f'<row r="{r}">{_cell(f"A{r}", title, 4, False)}</row>')
    r += 2
    hdr = "".join(
        _cell(f"{col_letter(c)}{r}", h, 3 if c in wk else 1, False) for c, h in enumerate(header)
    )
    out.append(f'<row r="{r}">{hdr}</row>')
    for row in rows:
        r += 1
        cells = "".join(
            _cell(f"{col_letter(c)}{r}", v, 2 if c in wk else 0, c >= number_from_col and _num(v))
            for c, v in enumerate(row)
        )
        out.append(f'<row r="{r}">{cells}</row>')
    r += 1
    tot = "".join(
        _cell(f"{col_letter(c)}{r}", v, 3 if c in wk else 1, c >= number_from_col and _num(v))
        for c, v in enumerate(total_row)
    )
    out.append(f'<row r="{r}">{tot}</row>')
    r += 3
    step = max(1, len(header) // max(1, len(signatures)))
    sig = "".join(
        _cell(f"{col_letter(min(len(header) - 1, i * step))}{r}", s, 4, False)
        for i, s in enumerate(signatures)
    )
    out.append(f'<row r="{r}">{sig}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        '<sheetViews><sheetView workbookViewId="0"><pane xSplit="4" ySplit="3" topLeftCell="E4" state="frozen"/></sheetView></sheetViews>'
        f"<sheetData>{''.join(out)}</sheetData>"
        f'<pageSetup orientation="{"landscape" if landscape else "portrait"}" fitToWidth="1" fitToHeight="0"/>'
        "</worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml", _WB)
        z.writestr("xl/_rels/workbook.xml.rels", _WB_RELS)
        z.writestr("xl/styles.xml", _STYLES)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()
