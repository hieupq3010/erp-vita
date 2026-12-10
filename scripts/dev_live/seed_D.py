"""Seed Agent D (Wave 3.2): chính sách nội bộ có phiên bản + xác nhận đọc, quy tắc lương thưởng, nhập sao kê sổ quỹ,
hóa đơn điện tử đủ vòng đời. Idempotent theo mã/tiêu đề; mọi ghi đi qua API whitelisted thật (RBAC + guard)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, HR, KEEPER, SALES, TODAY, M
from .shim import frappe

HC = M + "hrm_comp.api.hrm_comp."
TR = M + "treasury.api.treasury."
EI = M + "einvoice.api.einvoice."


def _exists(doctype: str, **flt: Any) -> bool:
    return bool(frappe.get_all(doctype, filters=flt, limit_page_length=1))


def _positions(*p: str) -> str:
    return json.dumps(list(p), ensure_ascii=False)


# ---------------------------------------------------------------- 1. chính sách nội bộ
ATLD_V1 = (
    "<h2>An toàn lao động tại kho</h2>"
    "<p>Mọi nhân viên kho phải đọc kỹ và tuân thủ các quy định sau.</p>"
    "<ul><li>Mang găng tay và giày bảo hộ khi xuống hàng.</li>"
    "<li>Không xếp pallet quá <strong>3 tầng</strong>.</li></ul>"
)
ATLD_V2 = (
    "<h2>An toàn lao động tại kho (bản cập nhật)</h2>"
    "<p>Bản này bổ sung quy định về hàng lạnh và biển cảnh báo.</p>"
    "<ul><li>Mang găng tay, giày bảo hộ và <strong>mũ cứng</strong> khi xuống hàng.</li>"
    "<li>Không xếp pallet quá 3 tầng; hàng nặng đặt tầng thấp nhất.</li>"
    "<li>Kho lạnh: không ở trong quá <em>30 phút</em> liên tục.</li></ul>"
    '<p>Xem thêm <a href="https://vita.example/an-toan">hướng dẫn an toàn</a>.</p>'
)
HH_V1 = (
    "<h2>Chính sách hoa hồng kinh doanh</h2>"
    "<p>Hoa hồng tính theo doanh số thực thu trong tháng, theo bậc lũy tiến.</p>"
    "<ol><li>Dưới 100 triệu: 0,5%.</li><li>Từ 100 đến 300 triệu: 1%.</li><li>Trên 300 triệu: 1,5%.</li></ol>"
)
HH_V2 = (
    "<h2>Chính sách hoa hồng kinh doanh (từ quý 3)</h2>"
    "<p>Điều chỉnh bậc lũy tiến và áp trần hoa hồng 20 triệu mỗi tháng.</p>"
    "<ol><li>Dưới 100 triệu: 0,5%.</li><li>Từ 100 đến 300 triệu: 1%.</li><li>Trên 300 triệu: 1,5%, tối đa 20 triệu.</li></ol>"
    "<blockquote>Doanh số trả hàng trong tháng được trừ ngược.</blockquote>"
)
BM_V1 = (
    "<h2>Quy định bảo mật thông tin</h2>"
    "<p>Không chia sẻ tài khoản; dữ liệu khách hàng chỉ dùng cho mục đích công việc.</p>"
)


def seed_policies() -> None:
    if not _exists("Vita Policy", policy_code="ATLD-KHO"):
        r = api(
            HR,
            HC + "policy_create_draft",
            policy_code="ATLD-KHO",
            title="An toàn lao động tại kho",
            body=ATLD_V1,
            required_positions=_positions("Thủ kho", "Nhân viên"),
        )
        if r:
            api(HR, HC + "policy_publish", policy_code="ATLD-KHO", version=r["version"])
            for who in (KEEPER, SALES):
                api(
                    who,
                    HC + "policy_acknowledge",
                    policy_code="ATLD-KHO",
                    version=r["version"],
                    quiet=True,
                )
            v2 = api(
                HR,
                HC + "policy_create_draft",
                policy_code="ATLD-KHO",
                title="An toàn lao động tại kho",
                body=ATLD_V2,
                required_positions=_positions("Thủ kho", "Nhân viên"),
            )
            if v2:
                api(
                    HR,
                    HC + "policy_publish",
                    policy_code="ATLD-KHO",
                    version=v2["version"],
                )
                api(
                    KEEPER,
                    HC + "policy_acknowledge",
                    policy_code="ATLD-KHO",
                    version=v2["version"],
                    quiet=True,
                )
    if not _exists("Vita Policy", policy_code="HOA-HONG-KD"):
        r = api(
            HR,
            HC + "policy_create_draft",
            policy_code="HOA-HONG-KD",
            title="Chính sách hoa hồng kinh doanh",
            body=HH_V1,
            required_positions=_positions("Nhân viên", "Trưởng phòng"),
        )
        if r:
            api(
                HR,
                HC + "policy_publish",
                policy_code="HOA-HONG-KD",
                version=r["version"],
            )
            api(
                SALES,
                HC + "policy_acknowledge",
                policy_code="HOA-HONG-KD",
                version=r["version"],
                quiet=True,
            )
            v2 = api(
                HR,
                HC + "policy_create_draft",
                policy_code="HOA-HONG-KD",
                title="Chính sách hoa hồng kinh doanh",
                body=HH_V2,
                required_positions=_positions("Nhân viên", "Trưởng phòng"),
            )
            if v2:  # bản nháp v2 chưa phát hành: màn soạn hiển thị cả bản hiệu lực v1 và nháp v2
                REPORT["ok"].append("seed_D policy HOA-HONG-KD draft v2")
    if not _exists("Vita Policy", policy_code="BAO-MAT"):
        api(
            HR,
            HC + "policy_create_draft",
            policy_code="BAO-MAT",
            title="Quy định bảo mật thông tin",
            body=BM_V1,
            required_positions=_positions("Nhân viên", "Kế toán", "Thủ kho"),
        )


# ---------------------------------------------------------------- 2. quy tắc lương thưởng
def seed_rules() -> None:
    y = TODAY.year
    rules = (
        {
            "code": "HOA_HONG_BAC",
            "kind": "TIERED",
            "effective_from": f"{y}-01-01",
            "metric": "doanh_so",
            "positions": ["Nhân viên", "Trưởng phòng"],
            "tiers": [
                {"upto": "100000000", "value": "0.5"},
                {"upto": "300000000", "value": "1"},
                {"upto": None, "value": "1.5"},
            ],
            "gates": [{"metric": "cong_chuan", "op": ">=", "value": "20"}],
            "cap": "20000000",
        },
        {
            "code": "HOA_HONG_BAC",
            "kind": "TIERED",
            "effective_from": f"{y}-07-01",
            "metric": "doanh_so",
            "positions": ["Nhân viên", "Trưởng phòng"],
            "tiers": [
                {"upto": "100000000", "value": "0.6"},
                {"upto": "300000000", "value": "1.2"},
                {"upto": None, "value": "1.8"},
            ],
            "gates": [{"metric": "cong_chuan", "op": ">=", "value": "20"}],
            "cap": "25000000",
        },
        {
            "code": "THUONG_MOC_KPI",
            "kind": "BRACKET",
            "effective_from": f"{y}-01-01",
            "metric": "kpi_diem",
            "positions": ["Nhân viên"],
            "tiers": [
                {"upto": "70", "value": "0"},
                {"upto": "90", "value": "1500000"},
                {"upto": None, "value": "3000000"},
            ],
        },
        {
            "code": "THUONG_DON_VI",
            "kind": "PER_UNIT",
            "effective_from": f"{y}-01-01",
            "metric": "don_giao",
            "positions": ["Thủ kho"],
            "rate": "8000",
            "floor": "200000",
        },
    )
    have = {
        r["rule_key"]
        for r in frappe.get_all(
            "Vita Comp Rule", fields=["rule_key"], limit_page_length=200
        )
    }
    for d in rules:
        if f"{d['code']}@{d['effective_from']}" not in have:
            api(HR, HC + "comp_rule_save", definition=json.dumps(d, ensure_ascii=False))


# ---------------------------------------------------------------- 3. nhập sao kê sổ quỹ
def _d(n: int) -> str:
    return (TODAY - dt.timedelta(days=n)).strftime("%d/%m/%Y")


def _commit(
    book: str,
    rows: list[list[str]],
    mapping: dict[str, int | None],
    mode: str,
    name: str,
    positive_is: str = "IN",
) -> None:
    digest = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    api(
        ACC,
        TR + "statement_commit",
        book=book,
        rows=json.dumps(rows),
        mapping=json.dumps(mapping),
        mode=mode,
        positive_is=positive_is,
        file_name=name,
        file_hash=digest,
    )


def seed_statements() -> None:
    if _exists("Vita Cash Import Batch", book="NH-VCB"):
        return
    split = {
        "date": 0,
        "description": 1,
        "reference": 2,
        "debit": 3,
        "credit": 4,
        "amount": None,
        "balance": None,
    }
    _commit(
        "NH-VCB",
        [
            [_d(20), "BV Tam Anh thanh toan HD 0001", "FT001", "", "96000000"],
            [_d(19), "Phi quan ly tai khoan", "FT002", "55000", ""],
            [_d(18), "Thanh toan NCC Sao Mai", "FT003", "42000000", ""],
            [_d(17), "BV Cho Ray ung truoc don hang", "FT004", "", "150000000"],
        ],
        split,
        "SPLIT",
        "sao-ke-vcb-thang-truoc.csv",
    )
    _commit(
        "NH-VCB",
        [
            [_d(10), "Long Chau thanh toan cong no", "FT010", "", "28500000"],
            [_d(9), "Tien dien kho tong", "FT011", "6300000", ""],
        ],
        split,
        "SPLIT",
        "sao-ke-vcb-tuan-nay.csv",
    )
    signed = {
        "date": 0,
        "description": 1,
        "reference": None,
        "debit": None,
        "credit": None,
        "amount": 2,
        "balance": None,
    }
    _commit(
        "QT-HCM",
        [
            [_d(8), "Thu tien ban le", "4500000"],
            [_d(7), "Chi van chuyen noi bo", "-850000"],
            [_d(6), "Thu tien ban le", "7200000"],
        ],
        signed,
        "SIGNED",
        "so-quy-tien-mat.xlsx",
    )
    # Nhập lại tệp thứ hai: toàn bộ dòng trùng -> không ghi thêm (minh họa Dry-Run/DUPLICATE và idempotent).
    _commit(
        "NH-VCB",
        [[_d(10), "Long Chau thanh toan cong no", "FT010", "", "28500000"]],
        split,
        "SPLIT",
        "sao-ke-vcb-tuan-nay-lan-2.csv",
    )


# ---------------------------------------------------------------- 4. hóa đơn điện tử
def _cust(name: str, tax: str, addr: str, mail: str) -> dict[str, str]:
    return {"name": name, "tax_code": tax, "address": addr, "email": mail}


def _inv(
    src: str,
    customer: dict[str, str],
    lines: list[dict[str, Any]],
    key: str,
    issue_now: bool,
) -> dict[str, Any] | None:
    return api(
        ACC,
        EI + "create_invoice",
        source_doc=src,
        customer=json.dumps(customer, ensure_ascii=False),
        lines=json.dumps(lines, ensure_ascii=False),
        idempotency_key=key,
        issue_now=1 if issue_now else 0,
    )


def seed_invoices() -> None:
    if _exists("Vita E-Invoice", source_doc="SO-D-0001"):
        return
    ta = _cust(
        "Bệnh viện Đa khoa Tâm Anh",
        "0312345678",
        "2B Phổ Quang, Phú Nhuận",
        "ketoan@tamanh.example",
    )
    cr = _cust(
        "Bệnh viện Chợ Rẫy",
        "0301234567-001",
        "201B Nguyễn Chí Thanh, Quận 5",
        "tcct@choray.example",
    )
    lc = _cust(
        "Nhà thuốc Long Châu Q1", "0312345679", "Quận 1, TP.HCM", "dn@longchau.example"
    )
    bad = _cust("Phòng khám Hoàn Mỹ", "12345", "Quận 3, TP.HCM", "")
    gloves = {
        "name": "Găng tay nitrile (hộp 100)",
        "qty": "300",
        "net_rate": "190000",
        "vat_rate": "8",
    }
    mask = {
        "name": "Khẩu trang y tế 4 lớp (hộp 50)",
        "qty": "120",
        "net_rate": "45000",
        "vat_rate": "8",
    }
    gel = {
        "name": "Dung dịch sát khuẩn 500ml",
        "qty": "60",
        "net_rate": "72000",
        "vat_rate": "10",
    }

    _inv(
        "SO-D-0001", ta, [gloves, mask], "d-inv-1", True
    )  # đã phát hành, CQT tiếp nhận
    _inv("SO-D-0002", cr, [gel], "d-inv-2", False)  # nháp
    r3 = _inv("SO-D-0003", lc, [mask, gel], "d-inv-3", True)
    if r3:  # điều chỉnh tăng số lượng
        api(
            ACC,
            EI + "adjust",
            name=r3["name"],
            kind="INCREASE",
            reason="Bổ sung 20 hộp khẩu trang theo đơn bổ sung",
            customer=json.dumps(lc, ensure_ascii=False),
            lines=json.dumps([{**mask, "qty": "140"}, gel], ensure_ascii=False),
            idempotency_key="d-adj-3",
        )
    r4 = _inv("SO-D-0004", cr, [gloves], "d-inv-4", True)
    if r4:  # thay thế do sai số lượng
        api(
            ACC,
            EI + "replace",
            name=r4["name"],
            reason="Sai số lượng ghi trên hóa đơn gốc",
            customer=json.dumps(cr, ensure_ascii=False),
            lines=json.dumps([{**gloves, "qty": "250"}], ensure_ascii=False),
            idempotency_key="d-rep-4",
        )
    r5 = _inv("SO-D-0005", ta, [gel], "d-inv-5", True)
    if r5:  # hủy có biên bản thỏa thuận
        api(
            ACC,
            EI + "cancel",
            name=r5["name"],
            reason="Khách hủy đơn hàng trước khi giao",
            cancel_date=(TODAY - dt.timedelta(days=1)).isoformat(),
            agreement_no="BB-HUY-2026-014",
        )
    _inv(
        "SO-D-0006", bad, [mask], "d-inv-6", True
    )  # MST sai định dạng -> CQT từ chối (dry-run)


def run_D() -> None:
    for fn in (seed_policies, seed_rules, seed_statements, seed_invoices):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append(
                {"step": f"seed_D.{fn.__name__}", "error": f"{type(e).__name__}: {e}"}
            )
        try:
            frappe.db.commit()
        except Exception:  # noqa: BLE001, S110
            pass
