"""Đọc XLSX bằng stdlib (zipfile + ElementTree), không phụ thuộc openpyxl. Hàm thuần: bytes -> bảng chữ.

Chỉ đọc sheet đầu tiên; giá trị ô trả về dạng chuỗi (số giữ nguyên chữ số trong tệp, không qua float).
Chống tệp độc: giới hạn kích thước giải nén, từ chối XML có DOCTYPE/ENTITY (billion laughs/XXE).
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET  # đã chặn DOCTYPE/ENTITY trước khi parse

from vita_erp.vita_core.errors import InvalidArgumentError

MAX_UNCOMPRESSED = 20 * 1024 * 1024
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_CELL_REF = re.compile(r"^([A-Z]+)(\d+)$")
_EPOCH = date(1899, 12, 30)


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _read_member(zf: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = zf.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_UNCOMPRESSED:
        raise InvalidArgumentError("xlsx part too large")
    return zf.read(name)


def _parse(data: bytes) -> ET.Element:
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise InvalidArgumentError("xlsx contains forbidden XML declarations")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise InvalidArgumentError("xlsx is not valid XML") from e


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    raw = _read_member(zf, "xl/sharedStrings.xml")
    if raw is None:
        return []
    root = _parse(raw)
    out: list[str] = []
    for si in root.iter(f"{_NS}si"):
        out.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
    return out


def _first_sheet_path(zf: zipfile.ZipFile) -> str:
    wb = _read_member(zf, "xl/workbook.xml")
    rels = _read_member(zf, "xl/_rels/workbook.xml.rels")
    if wb is None or rels is None:
        raise InvalidArgumentError("not an xlsx workbook")
    sheet = next(iter(_parse(wb).iter(f"{_NS}sheet")), None)
    if sheet is None:
        raise InvalidArgumentError("workbook has no sheet")
    rid = sheet.get(f"{_REL_NS}id")
    for rel in _parse(rels):
        if rel.get("Id") == rid:
            target = rel.get("Target") or ""
            return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    raise InvalidArgumentError("sheet relationship not found")


def _serial_to_iso(text: str) -> str:
    """Ô ngày Excel (số serial) -> ISO; ô không phải số hợp lệ giữ nguyên."""
    try:
        serial = Decimal(text)
    except InvalidOperation:
        return text
    if serial != serial.to_integral_value() or not (20000 <= serial <= 80000):
        return text
    return (_EPOCH + timedelta(days=int(serial))).isoformat()


def read_xlsx(content: bytes, *, max_rows: int = 5000) -> list[list[str]]:
    """Sheet đầu -> danh sách dòng (mỗi dòng danh sách ô chuỗi, cùng độ dài)."""
    if not content.startswith(b"PK"):
        raise InvalidArgumentError("not an xlsx file")
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as e:
        raise InvalidArgumentError("not an xlsx file") from e
    with zf:
        strings = _shared_strings(zf)
        raw = _read_member(zf, _first_sheet_path(zf))
        if raw is None:
            raise InvalidArgumentError("sheet not found")
        # ô kiểu ngày: cần biết style nào là ngày; cách gọn là nhận diện bằng numFmt ở styles.xml
        date_styles = _date_style_ids(zf)
        rows: list[list[str]] = []
        for row in _parse(raw).iter(f"{_NS}row"):
            cells: dict[int, str] = {}
            for c in row.iter(f"{_NS}c"):
                m = _CELL_REF.match(c.get("r") or "")
                if m is None:
                    continue
                cells[_col_index(m.group(1))] = _cell_text(c, strings, date_styles)
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
            if len(rows) > max_rows:
                raise InvalidArgumentError("too many rows")
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def _cell_text(c: ET.Element, strings: list[str], date_styles: frozenset[int]) -> str:
    kind = c.get("t")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in c.iter(f"{_NS}t")).strip()
    v = c.find(f"{_NS}v")
    text = (v.text or "") if v is not None else ""
    if kind == "s":
        try:
            return strings[int(text)].strip()
        except (ValueError, IndexError):
            return ""
    if kind in ("str", "b", "e"):
        return text.strip()
    style = c.get("s")
    if style is not None and style.isdigit() and int(style) in date_styles:
        return _serial_to_iso(text)
    return text.strip()


_BUILTIN_DATE_FMTS = frozenset(range(14, 23)) | frozenset(range(45, 48))


def _date_style_ids(zf: zipfile.ZipFile) -> frozenset[int]:
    raw = _read_member(zf, "xl/styles.xml")
    if raw is None:
        return frozenset()
    root = _parse(raw)
    custom: set[int] = set()
    for nf in root.iter(f"{_NS}numFmt"):
        code = (nf.get("formatCode") or "").lower()
        if (
            re.search(r"[dmy]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", code))
            and nf.get("numFmtId", "").isdigit()
        ):
            custom.add(int(nf.get("numFmtId", "0")))
    ids: set[int] = set()
    cell_xfs = root.find(f"{_NS}cellXfs")
    if cell_xfs is not None:
        for i, xf in enumerate(cell_xfs):
            fmt = xf.get("numFmtId", "0")
            if fmt.isdigit() and (int(fmt) in _BUILTIN_DATE_FMTS or int(fmt) in custom):
                ids.add(i)
    return frozenset(ids)
