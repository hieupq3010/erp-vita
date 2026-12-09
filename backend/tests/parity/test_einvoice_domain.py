from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.einvoice.domain import lifecycle as lc
from vita_erp.modules.einvoice.domain import payload as pl
from vita_erp.modules.einvoice.domain.provider import (
    DryRunProvider,
    MockProvider,
    ProviderError,
    VietinvoiceAdapter,
)
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
PAYLOAD = {"payload_json": "{}"}


def test_payload_rounding_goes_to_last_taxed_line() -> None:
    lines = [
        pl.SourceLine("A", D(3), D("33333.33"), D(8)),
        pl.SourceLine("B", D(1), D("1000"), D(8)),
        pl.SourceLine("Gift", D(1), D(0), D(8)),
        pl.SourceLine("Ship", D(1), D("30000"), D(8), is_shipping=True),
    ]
    net = D(100000) + D(1000) + D(0) + D(30000)  # A = round(99999.99)=100000
    grand = net + D(8100)  # khác tổng thuế dòng (8080+...) -> dồn vào dòng B
    p = pl.build_payload(lines, grand)
    assert p.tax_total == grand - p.net_total
    assert p.lines[2].is_gift and p.lines[3].vat_rate == 0 and p.lines[3].tax_amount == 0
    assert p.lines[0].tax_amount == 8000  # dòng đầu giữ nguyên
    assert p.amount_in_words.endswith("đồng")


@settings(max_examples=150, deadline=None)
@given(
    rows=st.lists(
        st.tuples(st.integers(1, 20), st.integers(1, 10**6), st.sampled_from([0, 5, 8, 10])),
        min_size=1,
        max_size=8,
    ),
    drift=st.integers(-3, 3),
)
def test_tax_total_always_matches(rows: list[tuple[int, int, int]], drift: int) -> None:
    lines = [pl.SourceLine(f"L{i}", D(q), D(r), D(v)) for i, (q, r, v) in enumerate(rows)]
    net = sum((D(q) * D(r) for q, r, _ in rows), D(0))
    raw_tax = sum((D(q) * D(r) * D(v) / 100 for q, r, v in rows), D(0)).quantize(D(1))
    grand = net + raw_tax + drift
    has_tax = any(v > 0 for _, _, v in rows)
    if not has_tax and drift != 0:
        with pytest.raises(InvalidArgumentError):
            pl.build_payload(lines, grand)
        return
    try:
        p = pl.build_payload(lines, grand)
    except InvalidArgumentError:
        assert drift < 0  # tổng nhỏ hơn thuế tối thiểu: bị từ chối, không phải lỗi bất biến
        return
    assert p.tax_total == grand - p.net_total


@pytest.mark.parametrize(
    ("n", "text"),
    [(0, "Không đồng"), (1_500_000, "Một triệu năm trăm nghìn đồng"), (105, "Một trăm lẻ năm đồng"),
     (21, "Hai mươi mốt đồng"), (15, "Mười lăm đồng"), (1_000_005, "Một triệu không trăm lẻ năm đồng")],
)  # fmt: skip
def test_amount_in_words(n: int, text: str) -> None:
    assert pl.amount_in_words(D(n)) == text


def test_lifecycle_happy_path_and_audit() -> None:
    prov = MockProvider()
    inv = lc.Invoice("SI-1")
    inv = lc.issue(inv, prov, PAYLOAD, "u1", "k1")
    assert inv.status == lc.ISSUED and inv.number and inv.log[-1].ok
    again = lc.issue(inv, prov, PAYLOAD, "u1", "k1")  # chỉ refresh, không tạo trùng
    assert again is inv and prov.calls.count("issue") == 1
    inv = lc.adjust(inv, prov, PAYLOAD, "u2", "k2")
    assert inv.status == lc.ADJUSTED and inv.adjustments == 1
    inv = lc.replace_invoice(inv, prov, PAYLOAD, "u2", "k3")
    assert (
        inv.status == lc.REPLACED and inv.replaced_by and inv.provider_invoice_id != inv.replaced_by
    )
    assert [e.action for e in inv.log] == ["issue", "adjust", "replace"]
    with pytest.raises(lc.InvalidTransitionError):
        lc.cancel(inv, prov, "sai", "2026-12-09", "u3")


def test_invalid_transitions_and_cancel_requirements() -> None:
    prov = DryRunProvider()
    draft = lc.Invoice("SI-2")
    with pytest.raises(lc.InvalidTransitionError):
        lc.adjust(draft, prov, PAYLOAD, "u", "k")
    issued = lc.issue(draft, prov, PAYLOAD, "u", "k")
    assert issued.provider_invoice_id.startswith("dry-")
    with pytest.raises(InvalidArgumentError):
        lc.cancel(issued, prov, " ", "2026-12-09", "u")
    done = lc.cancel(issued, prov, "nhập sai MST", "2026-12-09", "u")
    assert done.status == lc.CANCELLED and done.provider_invoice_id == issued.provider_invoice_id
    for op in (lc.issue, lc.adjust, lc.replace_invoice):
        with pytest.raises(lc.InvalidTransitionError):
            op(done, prov, PAYLOAD, "u", "k2")


def test_provider_failure_goes_to_error_then_retry() -> None:
    prov = MockProvider(fail_next=1)
    inv = lc.issue(lc.Invoice("SI-3"), prov, PAYLOAD, "u", "k")
    assert inv.status == lc.ERROR and inv.error and not inv.log[-1].ok
    inv = lc.issue(inv, prov, PAYLOAD, "u", "k")
    assert inv.status == lc.ISSUED and inv.error == ""
    # provider lỗi khi điều chỉnh: giữ trạng thái, có log lỗi
    prov.fail_next = 1
    still = lc.adjust(inv, prov, PAYLOAD, "u", "k9")
    assert still.status == lc.ISSUED and not still.log[-1].ok


def test_mock_idempotent_by_key() -> None:
    prov = MockProvider()
    assert prov.issue(PAYLOAD, "same") == prov.issue(PAYLOAD, "same")
    assert prov.issue(PAYLOAD, "other").invoice_id != prov.issue(PAYLOAD, "same").invoice_id


def test_vietinvoice_has_no_network_and_secret_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("VITA_EINVOICE_TAX_CODE", "VITA_EINVOICE_USERNAME", "VITA_EINVOICE_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ProviderError):
        VietinvoiceAdapter(base_url="https://x.invalid").issue(PAYLOAD, "k")
    monkeypatch.setenv("VITA_EINVOICE_TAX_CODE", "0100000000")
    monkeypatch.setenv("VITA_EINVOICE_USERNAME", "u@example.com")
    monkeypatch.setenv("VITA_EINVOICE_PASSWORD", "pw")
    with pytest.raises(ProviderError, match="network transport not configured"):
        VietinvoiceAdapter(base_url="https://x.invalid").issue(PAYLOAD, "k")
    calls: list[tuple[str, str]] = []

    def transport(m: str, url: str, body: object, headers: object) -> dict[str, str]:
        calls.append((m, url))
        return (
            {"accessToken": "t"}
            if url.endswith("/sign-in")
            else {"invoiceId": "7", "series": "C", "number": "1"}
        )

    ad = VietinvoiceAdapter(transport=transport, base_url="https://x.invalid")  # type: ignore[arg-type]
    assert ad.issue(PAYLOAD, "k").invoice_id == "7"
    assert [c[1] for c in calls] == [
        "https://x.invalid/sign-in",
        "https://x.invalid/invoice/create-and-sign-hsm",
    ]
