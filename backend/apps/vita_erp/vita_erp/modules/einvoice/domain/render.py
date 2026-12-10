"""Bản thể hiện hóa đơn dry-run: XML (UTF-8) và PDF tối giản. Hàm thuần, không I/O, không gọi mạng.

XML theo cấu trúc rút gọn của hóa đơn điện tử (HDon/DLHDon/TTChung/NDHDon). PDF viết tay (font
Helvetica/Courier chuẩn, không nhúng font) nên chữ có dấu được quy về ASCII; bản đầy đủ dấu là XML
và bản hiển thị trên màn hình. Cả hai đều mang dấu "CHAY THU" (dry-run), không phải hóa đơn hợp lệ.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Final
from xml.sax.saxutils import escape

from .document import Document

PDF_MIME: Final = "application/pdf"
XML_MIME: Final = "application/xml"


@dataclass(frozen=True)
class RenderContext:
    seller_name: str
    seller_tax_code: str
    series: str
    number: str
    lookup_code: str
    status: str
    issue_date: str  # YYYY-MM-DD
    kind: str = "ORIGINAL"  # ORIGINAL | REPLACEMENT
    original_ref: str = ""  # "ký hiệu-số" của hóa đơn gốc khi thay thế
    adjustment_of: str = ""  # "ký hiệu-số" của hóa đơn được điều chỉnh


def _vnd(value: str) -> str:
    n = int(Decimal(value))
    return f"{n:,}".replace(",", ".")


def render_xml(doc: Document, ctx: RenderContext) -> str:
    e = escape
    p = doc.payload
    related = ""
    if ctx.kind == "REPLACEMENT" or ctx.adjustment_of:
        tchdon = "1" if ctx.kind == "REPLACEMENT" else "2"
        ref = ctx.original_ref or ctx.adjustment_of
        related = f"<TTHDLQuan><TCHDon>{tchdon}</TCHDon><SHDCLQuan>{e(ref)}</SHDCLQuan></TTHDLQuan>"
    rows = "".join(
        "<HHDVu>"
        f"<TChat>1</TChat><STT>{i}</STT><THHDVu>{e(ln.name)}</THHDVu>"
        f"<SLuong>{ln.qty}</SLuong><DGia>{ln.unit_price}</DGia><ThTien>{ln.net_amount}</ThTien>"
        f"<TSuat>{ln.vat_rate}%</TSuat><TThue>{ln.tax_amount}</TThue>"
        "</HHDVu>"
        for i, ln in enumerate(p.lines, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<HDon><DLHDon><TTChung>"
        "<PBan>dry-run</PBan><THDon>Hóa đơn giá trị gia tăng (bản chạy thử)</THDon>"
        f"<KHHDon>{e(ctx.series)}</KHHDon><SHDon>{e(ctx.number)}</SHDon><MTCuu>{e(ctx.lookup_code)}</MTCuu>"
        f"<NLap>{e(ctx.issue_date)}</NLap><DVTTe>VND</DVTTe><TThai>{e(ctx.status)}</TThai>{related}"
        "</TTChung><NDHDon>"
        f"<NBan><Ten>{e(ctx.seller_name)}</Ten><MST>{e(ctx.seller_tax_code)}</MST></NBan>"
        f"<NMua><Ten>{e(doc.customer.name)}</Ten><MST>{e(doc.customer.tax_code)}</MST>"
        f"<DChi>{e(doc.customer.address)}</DChi><Email>{e(doc.customer.email)}</Email></NMua>"
        f"<DSHHDVu>{rows}</DSHHDVu>"
        f"<TToan><TgTCThue>{p.net_total}</TgTCThue><TgTThue>{p.tax_total}</TgTThue>"
        f"<TgTTTBSo>{p.grand_total}</TgTTTBSo><TgTTTBChu>{e(p.amount_in_words)}</TgTTTBChu></TToan>"
        "</NDHDon></DLHDon><DSCKS><NBan>CHUA KY SO (dry-run)</NBan></DSCKS></HDon>\n"
    )


def _ascii(text: str) -> str:
    t = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return (
        "".join(c for c in t if unicodedata.category(c) != "Mn").encode("ascii", "replace").decode()
    )


def _pdf_text(s: str) -> str:
    return _ascii(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_lines(doc: Document, ctx: RenderContext) -> list[tuple[str, int, bool]]:
    """(chữ, cỡ, đậm) từng dòng của trang; tách riêng để kiểm thử nội dung mà không giải mã PDF."""
    p = doc.payload
    out: list[tuple[str, int, bool]] = [
        ("HOA DON GIA TRI GIA TANG - CHAY THU (DRY-RUN)", 13, True),
        (f"Ky hieu: {ctx.series}   So: {ctx.number}   Ngay lap: {ctx.issue_date}", 10, False),
        (f"Ma tra cuu: {ctx.lookup_code or '-'}   Trang thai: {ctx.status}", 10, False),
    ]
    if ctx.kind == "REPLACEMENT" and ctx.original_ref:
        out.append((f"Hoa don thay the cho: {ctx.original_ref}", 10, False))
    if ctx.adjustment_of:
        out.append((f"Dieu chinh cho hoa don: {ctx.adjustment_of}", 10, False))
    out += [
        ("", 10, False),
        (f"Nguoi ban: {ctx.seller_name}  MST: {ctx.seller_tax_code}", 10, False),
        (f"Nguoi mua: {doc.customer.name}  MST: {doc.customer.tax_code or '-'}", 10, False),
        (f"Dia chi: {doc.customer.address or '-'}", 10, False),
        ("", 10, False),
        (
            f"{'STT':<4}{'Ten hang hoa, dich vu':<34}{'SL':>8}{'Don gia':>14}{'Thanh tien':>15}{'VAT':>5}",
            9,
            True,
        ),
    ]
    for i, ln in enumerate(p.lines, start=1):
        name = _ascii(ln.name)[:32]
        out.append(
            (
                f"{i:<4}{name:<34}{ln.qty.normalize():>8f}{_vnd(str(ln.unit_price)):>14}{_vnd(str(ln.net_amount)):>15}{ln.vat_rate.normalize():>4f}%",
                9,
                False,
            )
        )
    out += [
        ("", 10, False),
        (f"Cong tien hang: {_vnd(str(p.net_total))} VND", 10, False),
        (f"Tien thue GTGT: {_vnd(str(p.tax_total))} VND", 10, False),
        (f"Tong thanh toan: {_vnd(str(p.grand_total))} VND", 11, True),
        (f"Bang chu: {_ascii(p.amount_in_words)}", 10, False),
        ("", 10, False),
        ("Ban the hien chay thu: khong phai hoa don hop le, chua ky so.", 8, False),
    ]
    return out


def render_pdf(doc: Document, ctx: RenderContext) -> bytes:
    """PDF 1 trang A4 hợp lệ (xref đúng), font Courier để các cột thẳng hàng."""
    ops: list[str] = ["BT"]
    y = 800
    for text, size, bold in pdf_lines(doc, ctx):
        ops.append(f"/{'F2' if bold else 'F1'} {size} Tf 1 0 0 1 40 {y} Tm ({_pdf_text(text)}) Tj")
        y -= size + 6
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
