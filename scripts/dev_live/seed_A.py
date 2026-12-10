"""Seed Agent A: Dự án (WBS, mốc, rủi ro), Chat/Họp/Lịch, HRM (máy chấm công, đơn từ). Idempotent theo tiêu đề."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, HR, KEEPER, SALES, SMGR, TENDER, TODAY, M, _iso  # noqa: F401
from .shim import frappe

P = M + "projects.api.projects."


def _day(n: int) -> str:
    return _iso(TODAY + dt.timedelta(days=n)) or ""


def _exists(doctype: str, **flt: Any) -> bool:
    return bool(frappe.get_all(doctype, filters=flt, limit_page_length=1))


def seed_projects() -> None:
    plans = (
        (
            "Triển khai ERP VITA giai đoạn 2",
            "rollout",
            SMGR,
            -20,
            70,
            [SALES, KEEPER, HR, ACC],
        ),
        ("Mở rộng kho Hà Nội", "warehouse", CEO, -10, 100, [KEEPER, SMGR]),
        ("Chuẩn hoá hồ sơ thầu 2027", "blank", TENDER, -5, 45, [SALES]),
    )
    for title, tpl, mgr, s, e, members in plans:
        if _exists("Vita Project", title=title):
            continue
        r = api(
            SMGR,
            P + "create_from_template",
            title=title,
            template=tpl,
            manager=mgr,
            start_date=_day(s),
            due_date=_day(e),
            description=f"{title}: bảo trợ bởi {mgr.split('@')[0]}, theo dõi tiến độ theo mốc hằng tuần.",
            members=json.dumps(members),
        )
        if not r:
            continue
        proj = r["name"]
        items = frappe.get_all(
            "Vita Work Item",
            filters={"project": proj},
            fields=["name", "title", "parent_item"],
            order_by="creation asc",
            limit_page_length=100,
        )
        people = [*members, SMGR]
        for i, it in enumerate(items):
            vals: dict[str, Any] = {"assignee": people[i % len(people)]}
            if it["parent_item"]:
                vals["status"] = ("Completed", "Working", "Pending Review", "Open")[
                    i % 4
                ]
                vals["checklist_json"] = json.dumps(
                    [
                        {"text": "Chuẩn bị", "done": True},
                        {"text": "Rà soát", "done": i % 2 == 0},
                    ]
                )
            elif i == 0:
                vals["status"] = "Completed"
            frappe.db.set_value("Vita Work Item", it["name"], vals)
        # Một việc trễ hạn có yêu cầu lùi hạn (mốc đổi hạn).
        groups = [it for it in items if not it["parent_item"]]
        if groups:
            late = groups[-1]["name"]
            frappe.db.set_value(
                "Vita Work Item",
                late,
                {
                    "due_date": _day(s + 12),
                    "deadline_request_json": json.dumps(
                        {
                            "new_due": _day(e - 5),
                            "reason": "Chờ nhà cung cấp xác nhận lịch",
                            "by": members[0],
                        }
                    ),
                },
            )
        for t, pr, im, d in (
            ("Nhà cung cấp trễ tiến độ", 4, 5, "Đơn hàng thiết bị có thể chậm 3 tuần."),
            ("Thiếu nhân sự vận hành", 3, 3, "Hai nhân viên kho nghỉ phép dài ngày."),
            ("Biến động tỷ giá", 2, 4, "Chi phí nhập khẩu thay đổi theo tỷ giá."),
        ):
            rk = api(
                SMGR,
                P + "add_risk",
                project=proj,
                title=t,
                probability=pr,
                impact=im,
                description=d,
                mitigation="Họp rà soát hàng tuần, chuẩn bị phương án thay thế.",
                risk_owner=mgr,
            )
            if rk and pr == 3:
                api(SMGR, P + "set_risk_status", name=rk["name"], status="Mitigating")
        frappe.db.commit()


C = M + "collab.api.collab."


def _at(day: int, hh: int, mm: int = 0) -> str:
    return dt.datetime.combine(
        TODAY + dt.timedelta(days=day), dt.time(hh, mm)
    ).isoformat(sep=" ")


def seed_collab() -> None:
    if not _exists("Vita Calendar Event", title="Giao ban kinh doanh"):
        rows = (
            (
                CEO,
                "Giao ban kinh doanh",
                0,
                9,
                10,
                "MEETING",
                "PUBLIC",
                [SMGR, SALES],
                "Phòng họp A",
            ),
            (
                CEO,
                "Họp ban giám đốc",
                1,
                14,
                16,
                "MEETING",
                "PUBLIC",
                [SMGR, ACC],
                "Phòng họp B",
            ),
            (
                SMGR,
                "Làm việc với Bệnh viện Chợ Rẫy",
                2,
                10,
                12,
                "MEETING",
                "PUBLIC",
                [SALES],
                "",
            ),
            (
                HR,
                "Phỏng vấn ứng viên kế toán",
                3,
                9,
                11,
                "MEETING",
                "PRIVATE",
                [ACC],
                "Phòng họp A",
            ),
            (KEEPER, "Kiểm kê kho tổng", 4, 8, 17, "TASK", "PUBLIC", [], ""),
            (ACC, "Chốt sổ cuối tháng", 6, 13, 17, "TASK", "PUBLIC", [], ""),
            (CEO, "Công tác Hà Nội", 8, 7, 18, "BUSY", "PUBLIC", [], ""),
            (SALES, "Nhắc nộp báo giá Tâm Anh", -2, 15, 16, "TASK", "PUBLIC", [], ""),
            (
                HR,
                "Tập huấn an toàn lao động",
                -5,
                8,
                11,
                "OTHER",
                "PUBLIC",
                [KEEPER, SALES, ACC],
                "Phòng đào tạo",
            ),
        )
        for who, title, d, h1, h2, kind, vis, att, room in rows:
            api(
                who,
                C + "create_event",
                title=title,
                starts_at=_at(d, h1),
                ends_at=_at(d, h2),
                kind=kind,
                visibility=vis,
                attendees=json.dumps(att),
                room=room,
                force=1,
            )
        # Sự kiện qua đêm.
        api(
            CEO,
            C + "create_event",
            title="Chuyến công tác Đà Nẵng",
            starts_at=_at(10, 20),
            ends_at=_at(11, 6),
            kind="BUSY",
            visibility="PUBLIC",
            attendees="[]",
            room="",
            force=1,
        )
    if not _exists("Vita Meeting", title="Họp rà soát tiến độ ERP"):
        past = api(
            CEO,
            C + "create_meeting",
            title="Họp rà soát tiến độ ERP",
            starts_at=_at(-3, 9),
            ends_at=_at(-3, 10, 30),
            participants=json.dumps(
                {
                    SMGR: "ATTENDEE",
                    HR: "SECRETARY",
                    SALES: "PRESENTER",
                    KEEPER: "ATTENDEE",
                }
            ),
            agenda=json.dumps(
                [
                    {
                        "title": "Tiến độ nhập liệu",
                        "presenter": SALES,
                        "minutes": 20,
                        "conclusion": "",
                    },
                    {
                        "title": "Kế hoạch đào tạo",
                        "presenter": HR,
                        "minutes": 15,
                        "conclusion": "",
                    },
                ]
            ),
            room="Phòng họp A",
        )
        if past:
            api(
                CEO,
                C + "finalize_minutes",
                name=past["name"],
                minutes="Thống nhất chốt dữ liệu nền trước thứ Sáu và mở đào tạo tuần sau.",
                action_items=json.dumps(
                    [
                        {
                            "id": "a1",
                            "text": "Chốt danh mục sản phẩm",
                            "assignee": KEEPER,
                            "due": _day(-1),
                        },
                        {
                            "id": "a2",
                            "text": "Gửi lịch đào tạo cho phòng ban",
                            "assignee": HR,
                            "due": _day(5),
                        },
                        {
                            "id": "a3",
                            "text": "Báo cáo tiến độ nhập liệu",
                            "assignee": SALES,
                            "due": _day(7),
                        },
                    ]
                ),
            )
    if not _exists("Vita Chat Channel", title="Kinh doanh"):
        ch = api(
            SMGR,
            C + "create_channel",
            title="Kinh doanh",
            kind="GROUP",
            members=json.dumps([SALES, ACC]),
        )
        if ch:
            for who, text in (
                (SMGR, "Tuần này ưu tiên chốt báo giá Tâm Anh."),
                (SALES, "Em đã gửi bản nháp, chờ anh duyệt."),
                (ACC, "Bên kế toán xác nhận công nợ khách rồi nhé."),
            ):
                api(who, C + "post_message", channel=ch["name"], body=text)
        dm = api(CEO, C + "find_or_create_dm", other=SMGR)
        if dm:
            api(
                CEO,
                C + "post_message",
                channel=dm["name"],
                body="Anh gửi em kế hoạch kho Hà Nội, xem giúp anh.",
            )
            api(
                SMGR,
                C + "post_message",
                channel=dm["name"],
                body="Dạ em nhận, chiều nay em phản hồi.",
            )


def seed_collab_more() -> None:
    """Sự kiện lặp, luồng trả lời trong chat và việc tạo từ tin nhắn (idempotent)."""
    if not _exists("Vita Calendar Event", title="Giao ban đầu tuần"):
        api(
            CEO,
            C + "create_event",
            title="Giao ban đầu tuần",
            starts_at=_at(-7, 8, 30),
            ends_at=_at(-7, 9),
            kind="MEETING",
            visibility="PUBLIC",
            attendees=json.dumps([SMGR, HR]),
            room="Phòng họp A",
            force=1,
            recurrence="WEEKLY",
            recur_until=_day(60),
        )
    ch = frappe.get_all(
        "Vita Chat Channel",
        filters={"title": "Kinh doanh"},
        pluck="name",
        limit_page_length=1,
    )
    if ch and not _exists("Vita Chat Message", channel=ch[0], parent_seq=1):
        api(
            SALES,
            C + "post_message",
            channel=ch[0],
            body="Báo giá Tâm Anh cần thêm chiết khấu 3%, anh duyệt giúp.",
            parent_seq=1,
        )
        api(
            SMGR,
            C + "post_message",
            channel=ch[0],
            body="Đồng ý, em gửi lại bản chốt trước 16h.",
            parent_seq=1,
        )
        api(
            SMGR,
            C + "create_task_from_message",
            channel=ch[0],
            seq=1,
            assignee=SALES,
            due_date=_day(2),
        )


def seed_hr_edit_profile() -> None:
    """HC-NS được sửa hồ sơ nhân viên (action edit_profile, toàn công ty); đi qua API ma trận thật."""
    pos = frappe.db.get_value("Employee", {"user_id": HR}, "designation")
    if not pos:
        return
    rows = frappe.get_all("Vita Position Role Matrix", filters={"position": pos},
                          fields=["module_id", "action", "scopes"], limit_page_length=5000)  # fmt: skip
    grants = [
        {
            "module": r["module_id"],
            "action": r["action"],
            "scopes": [x for x in (r["scopes"] or "").split(",") if x],
        }
        for r in rows
    ]
    if any(g["module"] == "mod_hrm" and g["action"] == "edit_profile" for g in grants):
        return
    grants.append(
        {"module": "mod_hrm", "action": "edit_profile", "scopes": ["COMPANY_ALL"]}
    )
    api(
        "Administrator",
        "vita_erp.vita_core.frappe_api.upsert_position_role_matrix",
        position=pos,
        grants_json=json.dumps(grants),
    )


def seed_hrm_punches() -> None:
    emps = frappe.get_all(
        "Employee", filters={"status": "Active"}, pluck="name", limit_page_length=8
    )
    rows: list[dict[str, str]] = []
    for back in range(1, 8):
        day = TODAY - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        for i, e in enumerate(emps):
            rows.append(
                {"employee": e, "time": f"{day.isoformat()} 08:{20 + i:02d}:00"}
            )
            rows.append(
                {"employee": e, "time": f"{day.isoformat()} 17:{35 + i:02d}:00"}
            )
    if rows:
        api(
            HR,
            M + "hrm.api.hrm.import_punches",
            rows=json.dumps(rows),
            source="MAY_CHAM_CONG",
        )


def seed_hrm_attendance_config() -> None:
    """HC-NS được cấu hình chấm công (mod_hrm.manage_config) + cấu hình mẫu và một văn phòng phụ."""
    pos = frappe.db.get_value("Employee", {"user_id": HR}, "designation")
    if not pos:
        return
    rows = frappe.get_all("Vita Position Role Matrix", filters={"position": pos},
                          fields=["module_id", "action", "scopes"], limit_page_length=5000)  # fmt: skip
    grants = [
        {
            "module": r["module_id"],
            "action": r["action"],
            "scopes": [x for x in (r["scopes"] or "").split(",") if x],
        }
        for r in rows
    ]
    if not any(
        g["module"] == "mod_hrm" and g["action"] == "manage_config" for g in grants
    ):
        grants.append(
            {"module": "mod_hrm", "action": "manage_config", "scopes": ["COMPANY_ALL"]}
        )
        api(
            "Administrator",
            "vita_erp.vita_core.frappe_api.upsert_position_role_matrix",
            position=pos,
            grants_json=json.dumps(grants),
        )
    api(
        HR,
        M + "hrm.api.hrm.save_attendance_settings",
        effective_date=_day(-30),
        shift_start="08:00",
        shift_end="17:30",
        outside_mode="FLAG",
    )
    if not _exists("Vita Geofence", geofence_name="Văn phòng phụ Quận 7"):
        api(
            HR,
            M + "hrm.api.hrm.save_geofence",
            geofence_name="Văn phòng phụ Quận 7",
            lat=10.7298,
            lng=106.7217,
            radius_m=120,
            branch="HCM",
        )


def run_a() -> None:
    for fn in (
        seed_projects,
        seed_collab,
        seed_collab_more,
        seed_hr_edit_profile,
        seed_hrm_punches,
        seed_hrm_attendance_config,
    ):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append(
                {"step": f"A.{fn.__name__}", "error": f"{type(e).__name__}: {e}"}
            )
        try:
            frappe.db.commit()
        except Exception:  # noqa: BLE001
            pass
