# ruff: noqa: E501
"""Chuyển đổi 1 chạm Lead -> Khách (+Liên hệ) -> Deal -> Báo giá/Hợp đồng.

Thuần: `plan_conversion` quyết định sẽ ghi gì (cũng là `simulate_convert`, không ghi); `apply_plan`
là mô hình sổ cái trong bộ nhớ dùng để chứng minh bất biến bằng Hypothesis. Service Frappe thực hiện
đúng cùng một kế hoạch bằng ORM. Idempotent theo khoá `crm-convert:<lead>`: gọi lại không tạo trùng.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

from .deal import first_stage, product_line_of, stages_of
from .lead import CONVERTED, LeadTransitionError
from .party import DuplicateMatch, Party, find_duplicates

PLAN_CREATE = "CREATE"
PLAN_ALREADY = "ALREADY_CONVERTED"
PLAN_DUPLICATES = "DUPLICATES"


def conversion_key(lead: str) -> str:
    return f"crm-convert:{lead}"


@dataclass(frozen=True)
class LeadSnapshot:
    name: str
    lead_name: str = ""
    company_name: str = ""
    mobile_no: str = ""
    email_id: str = ""
    city: str = ""
    source: str = ""
    status: str = "Open"
    lead_owner: str = ""
    tax_id: str = ""


@dataclass(frozen=True)
class ConversionRequest:
    lead: LeadSnapshot
    caller: str
    with_deal: bool = False
    pipeline: str = ""
    sales_person: str = ""  # Sales Person của lead_owner (nếu có); rỗng -> người gọi
    force_create: bool = False  # "vẫn tạo" dù trùng
    link_customer_id: str = ""  # nối vào khách có sẵn thay vì tạo mới
    want_quotation: bool = False
    want_contract: bool = False


@dataclass(frozen=True)
class NewCustomer:
    kind: str  # Company | Individual
    name: str
    owner: str
    tax_id: str


@dataclass(frozen=True)
class NewContact:
    first_name: str
    phone: str
    email: str


@dataclass(frozen=True)
class NewDeal:
    pipeline: str
    stage: str
    probability: int
    product_line: str
    sales_person: str


@dataclass(frozen=True)
class CustomerRec:
    id: str
    kind: str
    name: str
    owner: str
    tax_id: str


@dataclass(frozen=True)
class ContactRec:
    id: str
    customer_id: str
    first_name: str
    phone: str
    email: str


@dataclass(frozen=True)
class DealRec:
    id: str
    customer_id: str
    lead: str
    pipeline: str
    stage: str
    product_line: str
    sales_person: str


@dataclass(frozen=True)
class ConversionRec:
    key: str
    lead: str
    customer_id: str
    contact_id: str
    deal_id: str
    quotation_key: str
    contract_key: str
    lead_source: str
    lead_city: str


@dataclass(frozen=True)
class ConversionPlan:
    status: str  # CREATE | ALREADY_CONVERTED | DUPLICATES
    key: str
    existing: ConversionRec | None = None
    duplicates: tuple[DuplicateMatch, ...] = ()
    reuse_customer_id: str = ""
    customer: NewCustomer | None = None
    contact: NewContact | None = None
    deal: NewDeal | None = None
    quotation_key: str = ""  # khoá idempotent gửi sang Port Báo giá (rỗng = không tạo)
    contract_key: str = ""

    @property
    def writes(self) -> bool:
        return self.status == PLAN_CREATE


@dataclass(frozen=True)
class Ledger:
    customers: tuple[CustomerRec, ...] = ()
    contacts: tuple[ContactRec, ...] = ()
    deals: tuple[DealRec, ...] = ()
    conversions: tuple[ConversionRec, ...] = field(default_factory=tuple)

    def parties(self) -> tuple[Party, ...]:
        phones = {c.customer_id: c.phone for c in self.contacts}
        return tuple(Party(c.id, c.name, phones.get(c.id, ""), c.tax_id) for c in self.customers)

    def conversion_of(self, lead: str) -> ConversionRec | None:
        for c in self.conversions:
            if c.lead == lead:
                return c
        return None


def _validate(req: ConversionRequest) -> None:
    lead = req.lead
    if lead.status == CONVERTED:
        raise LeadTransitionError("Lead đã chuyển đổi, không chuyển lần nữa.")
    if not lead.lead_name.strip() and not lead.company_name.strip():
        raise InvalidArgumentError("Lead thiếu tên người liên hệ và tên đơn vị")
    if req.with_deal:
        if not req.pipeline:
            raise InvalidArgumentError("Chuyển kèm deal thì bắt buộc chọn luồng bán hàng")
        stages_of(req.pipeline)  # luồng phải tồn tại
    elif req.want_quotation or req.want_contract:
        raise InvalidArgumentError("Báo giá/Hợp đồng chỉ tạo được khi chuyển kèm deal")


def plan_conversion(
    req: ConversionRequest, existing_parties: Sequence[Party], existing: ConversionRec | None
) -> ConversionPlan:
    """Kế hoạch chuyển đổi, tất định. Không ghi gì; trùng & chưa 'vẫn tạo' -> chỉ trả danh sách trùng."""
    key = conversion_key(req.lead.name)
    if existing is not None:
        return ConversionPlan(PLAN_ALREADY, key, existing=existing)
    _validate(req)
    lead = req.lead
    display = lead.company_name.strip() or lead.lead_name.strip()
    reuse = ""
    if req.link_customer_id:
        if all(p.id != req.link_customer_id for p in existing_parties):
            raise InvalidArgumentError("Khách hàng cần nối không tồn tại")
        reuse = req.link_customer_id
    else:
        dups = find_duplicates(display, lead.mobile_no, lead.tax_id, existing_parties)
        if dups and not req.force_create:
            return ConversionPlan(PLAN_DUPLICATES, key, duplicates=dups)
    customer = (
        None
        if reuse
        else NewCustomer(
            kind="Company" if lead.company_name.strip() else "Individual",
            name=display,
            owner=lead.lead_owner or req.caller,
            tax_id=lead.tax_id,
        )
    )
    # SĐT/email KHÔNG vào Customer: tạo Contact riêng (manifest).
    contact = NewContact(
        first_name=lead.lead_name.strip() or display, phone=lead.mobile_no, email=lead.email_id
    )
    deal: NewDeal | None = None
    if req.with_deal:
        st = first_stage(req.pipeline)
        deal = NewDeal(
            pipeline=req.pipeline,
            stage=st.name,
            probability=st.probability,
            product_line=product_line_of(req.pipeline) or "",
            sales_person=req.sales_person or req.caller,
        )
    return ConversionPlan(
        PLAN_CREATE,
        key,
        reuse_customer_id=reuse,
        customer=customer,
        contact=contact,
        deal=deal,
        quotation_key=f"{key}:quotation" if deal and req.want_quotation else "",
        contract_key=f"{key}:contract" if deal and req.want_contract else "",
    )


def apply_plan(ledger: Ledger, req: ConversionRequest, plan: ConversionPlan) -> Ledger:
    """Áp kế hoạch lên sổ cái trong bộ nhớ. Kế hoạch không ghi (ALREADY/DUPLICATES) -> giữ nguyên."""
    if not plan.writes:
        return ledger
    assert_invariant(ledger.conversion_of(req.lead.name) is None, "crm.convert_not_duplicated")
    customers = ledger.customers
    if plan.customer is not None:
        cid = f"CUS-{len(customers) + 1:05d}"
        customers = (
            *customers,
            CustomerRec(cid, plan.customer.kind, plan.customer.name, plan.customer.owner,
                        plan.customer.tax_id),
        )  # fmt: skip
    else:
        cid = plan.reuse_customer_id
    assert plan.contact is not None
    contact_id = f"CON-{len(ledger.contacts) + 1:05d}"
    contacts = (
        *ledger.contacts,
        ContactRec(
            contact_id, cid, plan.contact.first_name, plan.contact.phone, plan.contact.email
        ),
    )
    deals = ledger.deals
    deal_id = ""
    if plan.deal is not None:
        deal_id = f"DEAL-{len(deals) + 1:05d}"
        d = plan.deal
        deals = (*deals, DealRec(deal_id, cid, req.lead.name, d.pipeline, d.stage, d.product_line,
                                 d.sales_person))  # fmt: skip
    rec = ConversionRec(
        plan.key, req.lead.name, cid, contact_id, deal_id, plan.quotation_key, plan.contract_key,
        req.lead.source, req.lead.city,
    )  # fmt: skip
    return Ledger(customers, contacts, deals, (*ledger.conversions, rec))


def convert_in_ledger(ledger: Ledger, req: ConversionRequest) -> tuple[Ledger, ConversionPlan]:
    plan = plan_conversion(req, ledger.parties(), ledger.conversion_of(req.lead.name))
    return apply_plan(ledger, req, plan), plan
