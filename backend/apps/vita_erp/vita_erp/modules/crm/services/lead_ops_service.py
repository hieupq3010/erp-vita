"""Vận hành lead: log kết quả liên hệ, tag, trực nhận lead mới, leo thang lead chưa phản hồi.

Quyền kiểm ở server theo từng bản ghi (Data Scope). Job nền không dùng quyền người dùng nhưng chỉ
chạm lead còn mở và đều ghi audit + thông báo; module tắt thì bỏ qua.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from urllib.parse import quote

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify, rbac, registry
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import (
    can_user,
    check,
    get_setting,
    requested_modules,
    write_audit,
)

from ..domain import lead as ld
from ..domain import leadops as lo

MODULE = "mod_crm"
LEAD = "Vita Lead"
OUTCOME = "Vita Lead Outcome"
DUTY = "Vita Sales Duty"


def _get(name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(LEAD, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{LEAD} {name} not found") from e


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(
        owner=doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _now() -> datetime:
    return datetime.now()


# ---------------------------------------------------------------- tag + log kết quả
def set_tags(name: str, tags: Any) -> dict[str, Any]:
    doc = _get(name, lock=True)
    check(MODULE, "write", _record(doc))
    if getattr(doc, "is_deleted", 0):
        raise InvalidArgumentError("Lead đã nằm trong thùng rác")
    clean = lo.normalize_tags(tags)
    doc.tags = lo.join_tags(clean)
    doc.save()
    write_audit(LEAD, name, "tags", {"tags": clean})
    return {"name": name, "tags": clean}


def log_outcome(
    name: str, channel: str, result: str, note: str = "", next_action_date: str = ""
) -> dict[str, Any]:
    doc = _get(name, lock=True)
    check(MODULE, "write", _record(doc))
    if getattr(doc, "is_deleted", 0):
        raise InvalidArgumentError("Lead đã nằm trong thùng rác")
    today = date.today()
    nxt: date | None = None
    if next_action_date:
        try:
            nxt = date.fromisoformat(str(next_action_date)[:10])
        except ValueError:
            raise InvalidArgumentError("Ngày hẹn không hợp lệ") from None
    out = lo.clean_outcome(channel, result, note, nxt, today)
    row = frappe.get_doc({"doctype": OUTCOME, "lead": name, "channel": out.channel, "result": out.result,
                          "note": out.note, "next_action_date": out.next_action_date,
                          "logged_by": frappe.session.user,
                          "department": getattr(doc, "department", None),
                          "branch": getattr(doc, "branch", None)})  # fmt: skip
    row.insert()
    new_status = lo.status_after_outcome(_s(doc.status), out.result)
    if lo.is_response(out.result):
        doc.last_contact_on = today
        doc.waiting_since = _now()
        doc.escalation_level = 0
    if new_status != doc.status:
        ld.check_lead_transition(doc.status, new_status, via_convert=False)
        doc.status = new_status
    doc.save()
    write_audit(
        LEAD, name, "outcome", {"channel": out.channel, "result": out.result, "status": new_status}
    )
    return {"name": row.name, "lead": name, "status": new_status, "result": out.result}


def list_outcomes(name: str) -> list[dict[str, Any]]:
    doc = _get(name)
    check(MODULE, "read", _record(doc))
    rows = frappe.get_all(OUTCOME, filters={"lead": name},
                          fields=["name", "channel", "result", "note", "next_action_date", "logged_by", "creation"],
                          order_by="creation desc", limit_page_length=100)  # fmt: skip
    return [
        {
            **r,
            "next_action_date": _s(r.get("next_action_date"))[:10],
            "creation": _s(r.get("creation")),
        }
        for r in rows
    ]


# ---------------------------------------------------------------- đang trực
def my_duty() -> dict[str, Any]:
    check(MODULE, "read")
    row = frappe.db.get_value(
        DUTY, {"duty_user": frappe.session.user}, ["name", "on_duty", "since"], as_dict=True
    )
    return {
        "on_duty": bool(row and row.get("on_duty")),
        "since": _s(row.get("since")) if row else "",
    }


def set_duty(on_duty: bool) -> dict[str, Any]:
    """Bật/tắt "đang trực, nhận lead mới" cho CHÍNH MÌNH; cần quyền ghi để có thể nhận lead."""
    check(MODULE, "write")
    me = frappe.session.user
    name = frappe.db.get_value(DUTY, {"duty_user": me}, "name")
    now = _now()
    if name:
        frappe.db.set_value(DUTY, name, {"on_duty": 1 if on_duty else 0, "since": now})
    else:
        frappe.get_doc(
            {"doctype": DUTY, "duty_user": me, "on_duty": 1 if on_duty else 0, "since": now}
        ).insert()
    write_audit(DUTY, name or me, "duty", {"on": bool(on_duty)})
    return {"on_duty": bool(on_duty), "since": now.isoformat(sep=" ", timespec="seconds")}


def list_on_duty() -> list[dict[str, Any]]:
    check(MODULE, "read")
    rows = frappe.get_all(
        DUTY, filters={"on_duty": 1}, fields=["duty_user", "since"], limit_page_length=200
    )
    load = _open_load([r["duty_user"] for r in rows])
    return [
        {
            "user": r["duty_user"],
            "since": _s(r.get("since")),
            "open_leads": load.get(r["duty_user"], 0),
        }
        for r in rows
    ]


def _open_load(users: list[str]) -> dict[str, int]:
    if not users:
        return {}
    rows = frappe.get_all(LEAD, filters={"lead_owner": ["in", sorted(users)]},
                          fields=["lead_owner", "status", "is_deleted"], limit_page_length=5000)  # fmt: skip
    out = dict.fromkeys(users, 0)
    for r in rows:
        if not r.get("is_deleted") and ld.is_open(_s(r["status"])):
            out[_s(r["lead_owner"])] = out.get(_s(r["lead_owner"]), 0) + 1
    return out


def pick_assignee(doc: Any, exclude: tuple[str, ...] = ()) -> str | None:
    """Người trực ít lead nhất mà ĐƯỢC ghi lead này (quyền + Data Scope tính như thể họ là chủ lead)."""
    rows = frappe.get_all(DUTY, filters={"on_duty": 1}, fields=["duty_user"], limit_page_length=500)
    ok = [
        u for u in (r["duty_user"] for r in rows)
        if can_user(u, MODULE, "write",
                    rbac.Record(owner=u, department=getattr(doc, "department", None), branch=getattr(doc, "branch", None)))
    ]  # fmt: skip
    return lo.pick_on_duty(_open_load(ok), exclude)


def hand_over(doc: Any, to_user: str, why: str) -> None:
    """Chuyển lead cho `to_user`: chủ lead + chủ bản ghi (để Data Scope OWN_ONLY của họ thấy được)."""
    old = _s(doc.lead_owner)
    frappe.db.set_value(LEAD, doc.name, {"lead_owner": to_user, "owner": to_user,
                                         "waiting_since": _now(), "escalation_level": 0})  # fmt: skip
    write_audit(LEAD, doc.name, "assign", {"from": old, "to": to_user, "why": why})
    notify.notify([to_user], "lead.assigned", f"Lead mới giao cho bạn: {_s(doc.lead_name) or doc.name}", why,
                  f"/vita/crm/leads/{quote(str(doc.name), safe='')}", dedupe_key=f"lead-assign:{doc.name}:{to_user}:{_now():%Y%m%d%H%M}")  # fmt: skip


def auto_assign(name: str) -> dict[str, Any]:
    """Giao lead cho người đang trực (cần quyền `approve` của quản lý). Không ai trực -> 409 rõ ràng."""
    doc = _get(name, lock=True)
    check(MODULE, "approve", _record(doc))
    if not ld.is_open(_s(doc.status)):
        raise InvalidArgumentError("Lead đã đóng, không giao được")
    pick = pick_assignee(doc, (_s(doc.lead_owner),) if doc.lead_owner else ())
    if pick is None:
        raise InvalidArgumentError("Chưa có ai bật trạng thái đang trực để nhận lead")
    hand_over(doc, pick, "Giao tự động theo người đang trực")
    return {"name": name, "lead_owner": pick}


def reassign(name: str, to_user: str) -> dict[str, Any]:
    """Chuyển giao lead (B-043): người nhận phải ghi được lead; người chuyển cần `approve`."""
    doc = _get(name, lock=True)
    check(MODULE, "approve", _record(doc))
    if not ld.is_open(_s(doc.status)):
        raise InvalidArgumentError("Lead đã đóng, không chuyển được")
    rec = rbac.Record(
        owner=to_user,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )
    if not can_user(to_user, MODULE, "write", rec):
        raise InvalidArgumentError("Người nhận không có quyền xử lý lead này")
    hand_over(doc, to_user, "Chuyển giao thủ công")
    return {"name": name, "lead_owner": to_user}


# ---------------------------------------------------------------- leo thang
def sla_hours() -> int:
    try:
        return max(1, int(get_setting("vita_crm_lead_sla_hours")))
    except (TypeError, ValueError):
        return lo.DEFAULT_SLA_HOURS


def escalate(dry_run: bool = True, now: datetime | None = None) -> dict[str, Any]:
    """Leo thang lead mở chưa có phản hồi quá SLA: nhắc chủ lead, rồi chuyển người đang trực khác."""
    check(MODULE, "approve")
    return _escalate(dry_run, now or _now())


def _hours_between(a: Any, b: datetime) -> float:
    if not a:
        return 0.0
    try:
        t = a if isinstance(a, datetime) else datetime.fromisoformat(str(a).replace("T", " ")[:19])
    except ValueError:
        return 0.0
    return max(0.0, (b - t).total_seconds() / 3600)


def _escalate(dry_run: bool, now: datetime) -> dict[str, Any]:
    sla = sla_hours()
    rows = frappe.get_all(LEAD, filters={"status": ["in", ["Lead", "Open"]]},
                          fields=["name", "lead_name", "lead_owner", "waiting_since", "creation", "escalation_level", "is_deleted"],
                          limit_page_length=5000)  # fmt: skip
    plan: list[dict[str, Any]] = []
    for r in rows:
        if r.get("is_deleted"):
            continue
        waited = _hours_between(r.get("waiting_since") or r.get("creation"), now)
        step = lo.escalation_step(waited, int(r.get("escalation_level") or 0), sla)
        if step != "NONE":
            plan.append(
                {
                    "name": r["name"],
                    "step": step,
                    "hours": round(waited, 1),
                    "owner": _s(r.get("lead_owner")),
                }
            )
    done: list[dict[str, Any]] = []
    if not dry_run:
        for p in plan:
            doc = frappe.get_doc(LEAD, p["name"], for_update=True)
            title = _s(doc.lead_name) or doc.name
            if p["step"] == "REMIND":
                doc.escalation_level = 1
                doc.save(ignore_permissions=True)
                write_audit(LEAD, doc.name, "escalate_remind", {"hours": p["hours"]})
                notify.notify([p["owner"]] if p["owner"] else [], "lead.sla_remind", f"Lead chưa phản hồi: {title}",
                              f"Đã chờ {p['hours']} giờ, hãy liên hệ và ghi kết quả.", f"/vita/crm/leads/{quote(str(doc.name), safe='')}",
                              dedupe_key=f"lead-remind:{doc.name}:{now:%Y%m%d%H}")  # fmt: skip
                done.append({**p, "action": "reminded"})
                continue
            to = pick_assignee(doc, (p["owner"],) if p["owner"] else ())
            if to is None:  # không ai trực: dừng ở bậc cuối, báo chủ lead (không bỏ rơi im lặng)
                doc.escalation_level = lo.ESCALATION_FINAL
                doc.save(ignore_permissions=True)
                write_audit(LEAD, doc.name, "escalate_nobody", {"hours": p["hours"]})
                notify.notify([p["owner"]] if p["owner"] else [], "lead.sla_escalated", f"Lead quá hạn, chưa có người trực: {title}",
                              "", f"/vita/crm/leads/{quote(str(doc.name), safe='')}", dedupe_key=f"lead-final:{doc.name}")  # fmt: skip
                done.append({**p, "action": "no_one_on_duty"})
                continue
            hand_over(doc, to, f"Chủ cũ không phản hồi sau {p['hours']} giờ")
            frappe.db.set_value(LEAD, doc.name, "escalation_level", lo.ESCALATION_FINAL)
            if p["owner"]:
                notify.notify([p["owner"]], "lead.sla_escalated", f"Lead đã chuyển cho người khác: {title}", "",
                              f"/vita/crm/leads/{quote(str(doc.name), safe='')}", dedupe_key=f"lead-moved:{doc.name}:{to}")  # fmt: skip
            done.append({**p, "action": "reassigned", "to": to})
    return {"dry_run": dry_run, "sla_hours": sla, "candidates": plan, "done": done}


def escalate_run() -> None:
    """Scheduler 5 phút (hook). Module tắt thì bỏ qua."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    _escalate(False, _now())
