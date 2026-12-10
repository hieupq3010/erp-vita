from __future__ import annotations

import io
import re
from decimal import Decimal as D
from xml.etree import ElementTree as ET

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.einvoice.domain import adjustment as adj
from vita_erp.modules.einvoice.domain import document as dc
from vita_erp.modules.einvoice.domain import lifecycle as lc
from vita_erp.modules.einvoice.domain import render as rd
from vita_erp.modules.einvoice.domain import tax_transmission as tx
from vita_erp.modules.einvoice.domain.provider import DryRunProvider
from vita_erp.vita_core.errors import InvalidArgumentError

CUS = {
    "name": "Công ty ABC",
    "tax_code": "0312345678",
    "address": "Q1, TP.HCM",
    "email": "ketoan@abc.example",
}
L1 = {"name": "Máy đo đường huyết", "qty": "2", "net_rate": "1500000", "vat_rate": "8"}
L2 = {"name": "Que thử", "qty": "10", "net_rate": "250000", "vat_rate": "10"}


def _doc(
    lines: list[dict[str, str]] | None = None, customer: dict[str, str] | None = None
) -> dc.Document:
    return dc.build_document(dc.parse_customer(customer or CUS), dc.parse_lines(lines or [L1, L2]))


# ---- document ----


def test_document_totals_and_roundtrip() -> None:
    d = _doc()
    assert d.payload.net_total == D(5_500_000)
    assert d.payload.tax_total == D(240_000) + D(250_000)
    assert d.payload.grand_total == D(5_990_000)
    back = dc.from_json(dc.to_json(d))
    assert back == d and dc.to_json(back) == dc.to_json(d)


def test_legacy_payload_with_plain_customer_string_loads() -> None:
    d = dc.from_json(
        '{"customer": "Khách lẻ", "lines": [{"name": "X", "qty": 1, "net_rate": 1000, "vat_rate": 0}]}'
    )
    assert d.customer.name == "Khách lẻ" and d.payload.grand_total == D(1000)


@pytest.mark.parametrize(
    "bad",
    [
        [], [{"name": "", "qty": "1", "net_rate": "1"}], [{"name": "x", "qty": "0", "net_rate": "1"}],
        [{"name": "x", "qty": "1", "net_rate": "-1"}], [{"name": "x", "qty": "abc", "net_rate": "1"}],
        [{"name": "x", "qty": "1", "net_rate": "1", "vat_rate": "7"}], [{"name": "x", "qty": "NaN", "net_rate": "1"}],
    ],
)  # fmt: skip
def test_invalid_lines_rejected(bad: list[dict[str, str]]) -> None:
    with pytest.raises(InvalidArgumentError):
        dc.parse_lines(bad)


@pytest.mark.parametrize(
    "code,ok",
    [
        ("", True),
        ("0312345678", True),
        ("0312345678-001", True),
        ("031234567", False),
        ("abc", False),
        ("0312345678-01", False),
    ],
)
def test_tax_code_format(code: str, ok: bool) -> None:
    assert dc.is_valid_tax_code(code) is ok


def test_customer_validation() -> None:
    with pytest.raises(InvalidArgumentError):
        dc.parse_customer({"name": " "})
    with pytest.raises(InvalidArgumentError):
        dc.parse_customer({"name": "A", "email": "khong-hop-le"})


# ---- adjustment ----


def test_classify_increase_decrease_info() -> None:
    old = _doc()
    more = _doc([{**L1, "qty": "3"}, L2])
    less = _doc([{**L1, "qty": "1"}, L2])
    info = _doc(customer={**CUS, "address": "Q3, TP.HCM"})
    assert adj.classify(old, more) == adj.INCREASE
    assert adj.classify(old, less) == adj.DECREASE
    assert adj.classify(old, info) == adj.INFO
    with pytest.raises(InvalidArgumentError):
        adj.classify(old, _doc())  # y hệt: không có gì để điều chỉnh


def test_validate_requires_reason_and_matching_kind() -> None:
    old, more = _doc(), _doc([{**L1, "qty": "3"}, L2])
    rec = adj.validate(adj.INCREASE, old, more, "Khách lấy thêm 1 máy")
    assert rec.delta == str(more.payload.grand_total - old.payload.grand_total)
    with pytest.raises(InvalidArgumentError):
        adj.validate(adj.DECREASE, old, more, "sai loại")
    with pytest.raises(InvalidArgumentError):
        adj.validate(adj.INCREASE, old, more, "  ")
    with pytest.raises(InvalidArgumentError):
        adj.validate("SOMETHING", old, more, "x")


@settings(max_examples=80, deadline=None)
@given(
    st.integers(1, 500),
    st.integers(1, 500),
    st.integers(0, 3_000_000),
    st.sampled_from(["0", "5", "8", "10"]),
)
def test_property_adjust_kind_matches_total_delta(q1: int, q2: int, price: int, vat: str) -> None:
    a = _doc([{"name": "x", "qty": str(q1), "net_rate": str(price), "vat_rate": vat}])
    b = _doc([{"name": "x", "qty": str(q2), "net_rate": str(price), "vat_rate": vat}])
    delta = b.payload.grand_total - a.payload.grand_total
    if delta == 0:
        if q1 == q2:
            with pytest.raises(InvalidArgumentError):
                adj.classify(a, b)
        return
    expected = adj.INCREASE if delta > 0 else adj.DECREASE
    assert adj.classify(a, b) == expected
    assert adj.validate(expected, a, b, "lý do").delta == str(delta)


# ---- lifecycle ----

PAYLOAD = {"payload_json": "{}"}


def test_cancelled_invoice_cannot_be_adjusted_replaced_or_cancelled_again() -> None:
    prov = DryRunProvider()
    inv = lc.issue(lc.Invoice("SI-1"), prov, PAYLOAD, "u", "k1")
    done = lc.cancel_with_minutes(inv, prov, "Khách trả hàng", "2026-12-10", "BB-01/2026", "u")
    assert done.status == lc.CANCELLED and "BB-01/2026" in done.log[-1].detail
    assert lc.allowed_actions(done) == ()
    for op in (lc.adjust, lc.replace_invoice):
        with pytest.raises(lc.InvalidTransitionError):
            op(done, prov, PAYLOAD, "u", "k2")
    with pytest.raises(lc.InvalidTransitionError):
        lc.cancel_with_minutes(done, prov, "lại", "2026-12-10", "BB-02", "u")


def test_cancel_needs_reason_and_minutes_number() -> None:
    prov = DryRunProvider()
    inv = lc.issue(lc.Invoice("SI-2"), prov, PAYLOAD, "u", "k")
    with pytest.raises(InvalidArgumentError):
        lc.cancel_with_minutes(inv, prov, "lý do", "2026-12-10", "  ", "u")
    with pytest.raises(InvalidArgumentError):
        lc.cancel_with_minutes(inv, prov, " ", "2026-12-10", "BB-1", "u")


def test_replace_only_once_and_records_successor() -> None:
    prov = DryRunProvider()
    inv = lc.issue(lc.Invoice("SI-3"), prov, PAYLOAD, "u", "k")
    rep = lc.replace_invoice(inv, prov, PAYLOAD, "u", "k2")
    assert rep.status == lc.REPLACED and rep.replaced_by and rep.successor_number
    assert not lc.can(rep, "replace") and not lc.can(rep, "adjust")
    with pytest.raises(lc.InvalidTransitionError):
        lc.replace_invoice(rep, prov, PAYLOAD, "u", "k3")
    # dù trạng thái bị ép về ISSUED, đã có hóa đơn thay thế thì vẫn không thay thế lần hai
    forced = lc.Invoice("SI-3", lc.ISSUED, inv.provider_invoice_id, replaced_by=rep.replaced_by)
    assert not lc.can(forced, "replace")


def test_adjust_chain_then_replace_allowed() -> None:
    prov = DryRunProvider()
    inv = lc.issue(lc.Invoice("SI-4"), prov, PAYLOAD, "u", "k")
    for i in range(3):
        inv = lc.adjust(inv, prov, PAYLOAD, "u", f"a{i}")
    assert inv.status == lc.ADJUSTED and inv.adjustments == 3
    assert set(lc.allowed_actions(inv)) == {"adjust", "replace", "cancel"}


@settings(max_examples=60, deadline=None)
@given(st.lists(st.sampled_from(["issue", "adjust", "replace", "cancel"]), max_size=12))
def test_property_terminal_states_are_absorbing(ops: list[str]) -> None:
    prov = DryRunProvider()
    inv = lc.Invoice("SI-P")
    for n, op in enumerate(ops):
        was_terminal = inv.status in lc.TERMINAL
        try:
            if op == "issue":
                inv = lc.issue(inv, prov, PAYLOAD, "u", f"k{n}")
            elif op == "adjust":
                inv = lc.adjust(inv, prov, PAYLOAD, "u", f"k{n}")
            elif op == "replace":
                inv = lc.replace_invoice(inv, prov, PAYLOAD, "u", f"k{n}")
            else:
                inv = lc.cancel_with_minutes(inv, prov, "r", "2026-12-10", "BB", "u")
        except lc.InvalidTransitionError:
            assert not lc.can(inv, op)
            continue
        assert not was_terminal or (op == "issue" and inv.status in lc.TERMINAL)
        if inv.status == lc.REPLACED:
            assert inv.replaced_by


# ---- truyền nhận CQT ----


def test_tax_events_accept_valid_and_reject_bad_mst() -> None:
    ok = tx.dry_run_events("issue", "INV-1", "0312345678")
    assert [e.status for e in ok] == [tx.PENDING, tx.SENT, tx.ACCEPTED] and ok[-1].ref.startswith(
        "CQT"
    )
    assert ok[-1].ref == tx.dry_run_events("issue", "INV-1", "")[-1].ref  # tất định
    bad = tx.dry_run_events("cancel", "INV-1", "123")
    assert bad[-1].status == tx.REJECTED and tx.REJECT_MST in bad[-1].message
    with pytest.raises(InvalidArgumentError):
        tx.dry_run_events("hack", "INV-1", "")


def test_tax_state_machine() -> None:
    assert tx.can_move(None, tx.PENDING) and not tx.can_move(None, tx.SENT)
    assert tx.can_move(tx.REJECTED, tx.PENDING) and not tx.can_move(tx.ACCEPTED, tx.PENDING)
    with pytest.raises(tx.TaxTransitionError):
        tx.check_sequence([tx.PENDING, tx.ACCEPTED])


# ---- render ----

CTX = rd.RenderContext(
    "Công ty Novamed", "0312345678", "C26TAA", "00000007", "ABCD1234", lc.ISSUED, "2026-12-10"
)


def test_xml_is_well_formed_and_carries_totals() -> None:
    xml = rd.render_xml(_doc(), CTX)
    root = ET.fromstring(xml.encode("utf-8"))
    assert root.tag == "HDon"
    assert root.findtext(".//TgTTTBSo") == "5990000" and root.findtext(".//SHDon") == "00000007"
    assert len(root.findall(".//HHDVu")) == 2


def test_xml_escapes_hostile_text() -> None:
    d = _doc(customer={**CUS, "name": "A & B <script>"})
    root = ET.fromstring(rd.render_xml(d, CTX).encode("utf-8"))
    assert root.findtext(".//NMua/Ten") == "A & B <script>"


def test_replacement_xml_links_original() -> None:
    ctx = rd.RenderContext(
        "N",
        "0312345678",
        "C26TAA",
        "9",
        "X",
        lc.ISSUED,
        "2026-12-10",
        kind="REPLACEMENT",
        original_ref="C26TAA-7",
    )
    assert "<SHDCLQuan>C26TAA-7</SHDCLQuan>" in rd.render_xml(_doc(), ctx)


def test_pdf_is_structurally_valid() -> None:
    pdf = rd.render_pdf(_doc(), CTX)
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    start = int(re.search(rb"startxref\n(\d+)\n", pdf).group(1))  # type: ignore[union-attr]
    assert pdf[start : start + 4] == b"xref"
    for m in re.finditer(rb"(\d{10}) 00000 n", pdf):
        assert re.match(rb"\d+ 0 obj", pdf[int(m.group(1)) :])
    text = " ".join(t for t, _, _ in rd.pdf_lines(_doc(), CTX))
    assert "5.990.000" in text and "CHAY THU" in text
    io.BytesIO(pdf)  # chỉ để chắc là bytes thuần


def test_dryrun_provider_represent_offline() -> None:
    prov = DryRunProvider()
    assert prov.represent(_doc(), CTX, "pdf").startswith(b"%PDF")
    assert prov.represent(_doc(), CTX, "xml").startswith(b"<?xml")
    with pytest.raises(Exception, match=r"."):
        prov.represent(_doc(), CTX, "docx")
    prov.sync_sequence(41)
    assert prov.issue(PAYLOAD, "fresh").number.lstrip("0") == "42"
