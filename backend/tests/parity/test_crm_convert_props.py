"""Hypothesis: chuyển đổi Lead idempotent, không tạo trùng, không mất dữ liệu."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.crm.domain import convert as cv
from vita_erp.modules.crm.domain import deal
from vita_erp.modules.crm.domain.lead import LeadTransitionError
from vita_erp.vita_core.errors import InvalidArgumentError

names = st.text(alphabet="abcdefgh ĐđÂâ", min_size=1, max_size=12).filter(lambda s: s.strip() != "")
phones = st.one_of(st.just(""), st.from_regex(r"0[0-9]{9}", fullmatch=True))
pipelines = st.sampled_from(sorted(deal.PIPELINES))


@st.composite
def requests(draw: st.DrawFn, lead_id: str = "L-1") -> cv.ConversionRequest:
    with_deal = draw(st.booleans())
    return cv.ConversionRequest(
        lead=cv.LeadSnapshot(
            name=lead_id,
            lead_name=draw(st.one_of(st.just(""), names)),
            company_name=draw(st.one_of(st.just(""), names)),
            mobile_no=draw(phones),
            email_id=draw(st.sampled_from(["", "a@b.vn"])),
            city=draw(st.sampled_from(["", "Hà Nội"])),
            source=draw(st.sampled_from(["", "Zalo", "Giới thiệu"])),
            lead_owner=draw(st.sampled_from(["", "own@x.vn"])),
        ),
        caller="caller@x.vn",
        with_deal=with_deal,
        pipeline=draw(pipelines) if with_deal else "",
        force_create=draw(st.booleans()),
        want_quotation=with_deal and draw(st.booleans()),
        want_contract=with_deal and draw(st.booleans()),
    )


def _convert(
    ledger: cv.Ledger, req: cv.ConversionRequest
) -> tuple[cv.Ledger, cv.ConversionPlan] | None:
    try:
        return cv.convert_in_ledger(ledger, req)
    except (InvalidArgumentError, LeadTransitionError):
        return None  # đầu vào sai bị từ chối trước khi ghi gì


@settings(max_examples=200, deadline=None)
@given(requests())
def test_convert_twice_is_idempotent(req: cv.ConversionRequest) -> None:
    first = _convert(cv.Ledger(), req)
    if first is None:
        return
    ledger1, plan1 = first
    ledger2, plan2 = cv.convert_in_ledger(ledger1, req)
    assert ledger2 == ledger1  # gọi lại không đổi gì: không tạo trùng
    if plan1.writes:
        assert plan2.status == cv.PLAN_ALREADY and plan2.existing == ledger1.conversions[0]
        assert len(ledger1.conversions) == 1 and len(ledger1.contacts) == 1


@settings(max_examples=200, deadline=None)
@given(requests())
def test_convert_preserves_lead_data(req: cv.ConversionRequest) -> None:
    out = _convert(cv.Ledger(), req)
    assert out is None or out[1].writes  # sổ cái rỗng: không thể trùng
    if out is None:
        return
    ledger = out[0]
    rec = ledger.conversions[0]
    lead = req.lead
    contact = ledger.contacts[0]
    assert (contact.phone, contact.email) == (lead.mobile_no, lead.email_id)
    assert (rec.lead_source, rec.lead_city) == (lead.source, lead.city)
    cust = ledger.customers[0]
    assert cust.name == (lead.company_name.strip() or lead.lead_name.strip())
    assert cust.kind == ("Company" if lead.company_name.strip() else "Individual")
    assert (rec.deal_id != "") == req.with_deal and len(ledger.deals) == int(req.with_deal)
    if req.with_deal:
        assert ledger.deals[0].stage == deal.first_stage(req.pipeline).name
    assert rec.customer_id == contact.customer_id == cust.id


@settings(max_examples=150, deadline=None)
@given(requests("L-2"))
def test_duplicates_write_nothing_until_forced(req: cv.ConversionRequest) -> None:
    display = req.lead.company_name.strip() or req.lead.lead_name.strip()
    seed = cv.Ledger(customers=(cv.CustomerRec("CUS-X", "Company", display, "o", ""),))
    plain = replace(req, force_create=False, link_customer_id="")
    out = _convert(seed, plain)
    if out is None:
        return
    ledger, plan = out
    assert plan.status == cv.PLAN_DUPLICATES and ledger == seed  # không ghi gì
    forced = replace(plain, force_create=True)
    ledger2, plan2 = cv.convert_in_ledger(seed, forced)
    assert plan2.writes and len(ledger2.customers) == 2
    linked = replace(plain, link_customer_id="CUS-X")
    ledger3, _ = cv.convert_in_ledger(seed, linked)
    assert len(ledger3.customers) == 1 and ledger3.contacts[0].customer_id == "CUS-X"


@settings(max_examples=100, deadline=None)
@given(st.lists(requests("L-1"), min_size=2, max_size=4))
def test_same_lead_many_requests_single_conversion(reqs: list[cv.ConversionRequest]) -> None:
    ledger = cv.Ledger()
    for r in reqs:
        out = _convert(ledger, r)
        if out is not None:
            ledger = out[0]
    assert len(ledger.conversions) <= 1 and len(ledger.contacts) <= 1


def test_already_converted_lead_and_deal_validation() -> None:
    base = cv.LeadSnapshot("L", lead_name="A", status="Converted")
    with pytest.raises(LeadTransitionError):
        cv.plan_conversion(cv.ConversionRequest(base, "u"), (), None)
    ok = cv.LeadSnapshot("L", lead_name="A")
    with pytest.raises(InvalidArgumentError):
        cv.plan_conversion(cv.ConversionRequest(ok, "u", with_deal=True), (), None)
    with pytest.raises(InvalidArgumentError):
        cv.plan_conversion(cv.ConversionRequest(ok, "u", want_quotation=True), (), None)
    plan = cv.plan_conversion(cv.ConversionRequest(ok, "u"), (), None)
    assert plan.customer is not None and plan.customer.kind == "Individual"
