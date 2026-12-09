"""Seed Agent A: Dự án (WBS, mốc, rủi ro), Chat/Họp/Lịch, HRM (máy chấm công, đơn từ). Idempotent theo tiêu đề."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, HR, KEEPER, SALES, SMGR, TENDER, TODAY, M, _iso
from .shim import frappe

P = M + "projects.api.projects."


def _day(n: int) -> str:
    return _iso(TODAY + dt.timedelta(days=n)) or ""


def _exists(doctype: str, **flt: Any) -> bool:
    return bool(frappe.get_all(doctype, filters=flt, limit_page_length=1))


def seed_projects() -> None:
    plans = (
        ("Triển khai ERP VITA giai đoạn 2", "rollout", SMGR, -20, 70, [SALES, KEEPER, HR, ACC]),
        ("Mở rộng kho Hà Nội", "warehouse", CEO, -10, 100, [KEEPER, SMGR]),
        ("Chuẩn hoá hồ sơ thầu 2027", "blank", TENDER, -5, 45, [SALES]),
    )
    for title, tpl, mgr, s, e, members in plans:
        if _exists("Vita Project", title=title):
            continue
        r = api(SMGR, P + "create_from_template", title=title, template=tpl, manager=mgr, start_date=_day(s),
                due_date=_day(e), description=f"{title}: bảo trợ bởi {mgr.split('@')[0]}, theo dõi tiến độ theo mốc hằng tuần.",
                members=json.dumps(members))
        if not r:
            continue
        proj = r["name"]
        items = frappe.get_all("Vita Work Item", filters={"project": proj}, fields=["name", "title", "parent_item"],
                               order_by="creation asc", limit_page_length=100)
        people = [*members, SMGR]
        for i, it in enumerate(items):
            vals: dict[str, Any] = {"assignee": people[i % len(people)]}
            if it["parent_item"]:
                vals["status"] = ("Completed", "Working", "Pending Review", "Open")[i % 4]
                vals["checklist_json"] = json.dumps([{"text": "Chuẩn bị", "done": True}, {"text": "Rà soát", "done": i % 2 == 0}])
            elif i == 0:
                vals["status"] = "Completed"
            frappe.db.set_value("Vita Work Item", it["name"], vals)
        # Một việc trễ hạn có yêu cầu lùi hạn (mốc đổi hạn).
        groups = [it for it in items if not it["parent_item"]]
        if groups:
            late = groups[-1]["name"]
            frappe.db.set_value("Vita Work Item", late, {
                "due_date": _day(s + 12), "deadline_request_json": json.dumps(
                    {"new_due": _day(e - 5), "reason": "Chờ nhà cung cấp xác nhận lịch", "by": members[0]}),
            })
        for t, pr, im, d in (("Nhà cung cấp trễ tiến độ", 4, 5, "Đơn hàng thiết bị có thể chậm 3 tuần."),
                             ("Thiếu nhân sự vận hành", 3, 3, "Hai nhân viên kho nghỉ phép dài ngày."),
                             ("Biến động tỷ giá", 2, 4, "Chi phí nhập khẩu thay đổi theo tỷ giá.")):
            rk = api(SMGR, P + "add_risk", project=proj, title=t, probability=pr, impact=im, description=d,
                     mitigation="Họp rà soát hàng tuần, chuẩn bị phương án thay thế.", risk_owner=mgr)
            if rk and pr == 3:
                api(SMGR, P + "set_risk_status", name=rk["name"], status="Mitigating")
        frappe.db.commit()


def run_a() -> None:
    for fn in (seed_projects,):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append({"step": f"A.{fn.__name__}", "error": f"{type(e).__name__}: {e}"})
        try:
            frappe.db.commit()
        except Exception:  # noqa: BLE001
            pass


_UNUSED = (HR, ACC, KEEPER, SALES)
