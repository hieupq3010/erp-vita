"""Dịch vụ kanban gói thầu. Dữ liệu chỉ qua TenderPort; quyết định chuyển cột ở domain thuần."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, requested_modules

from .. import ports
from ..domain import kanban as kb
from .frappe_tender_port import FrappeTenderPort

MODULE = "mod_tender_kanban"


def _port() -> ports.TenderPort:
    if not ports.is_registered():  # mặc định; composition root có thể đã đăng ký bản khác
        ports.register(FrappeTenderPort)
    return ports.tender_port(requested_modules())


def _card_json(card: kb.TenderCard, today: date) -> dict[str, Any]:
    d = asdict(card)
    d["watchers"] = sorted(card.watchers)
    d["task_assignees"] = sorted(card.task_assignees)
    d["bid_value"] = None if card.bid_value is None else str(card.bid_value)
    d["guarantee_amount"] = None if card.guarantee_amount is None else str(card.guarantee_amount)
    d["bid_close"] = card.bid_close.isoformat() if card.bid_close else None
    d["guarantee_expiry"] = card.guarantee_expiry.isoformat() if card.guarantee_expiry else None
    lab = kb.deadline_label(card, today)
    d["deadline"] = {"kind": lab.kind, "text": lab.text}
    d["sla"] = kb.sla_bucket(card.bid_close, today)
    return d


def board(
    kind: str = "tat_ca", search: str = "", hospital: str = "", sla: str = "", owner: str = ""
) -> dict[str, Any]:
    check(MODULE, "read")
    user = frappe.session.user
    port = _port()
    today = date.today()
    visible: list[kb.TenderCard] = []
    for c in port.list_cards():
        level = kb.view_level(c, user, can_write=port.can_write(c.name, user))
        if level == "none":
            continue
        visible.append(kb.redact(c) if level == "brief" else c)
    cols = kb.build_board(visible, kb.BoardFilter(kind, search, hospital, sla, owner), user, today)
    return {
        "columns": [
            {"key": b.column.key, "label": b.column.label, "color": b.column.color,
             "cards": [_card_json(c, today) for c in b.cards]}
            for b in cols
        ],
        "filters": {"kinds": list(kb.FILTERS), "sla": list(kb.SLA_BUCKETS)},
    }  # fmt: skip


def move(name: str, column: str, ket_qua: str = "", trang_thai: str = "") -> dict[str, Any]:
    """Kéo thẻ sang cột. Server tính lại toàn bộ guard, không tin FE."""
    check(MODULE, "write")
    user = frappe.session.user
    port = _port()
    card = port.get_card(name)
    if not port.can_write(name, user):
        raise PermissionDeniedError("Bạn không có quyền chuyển cột gói thầu này.")
    plan = kb.plan_move(
        card.status, column, ket_qua=ket_qua, trang_thai=trang_thai,
        current_giai_doan=card.giai_doan,
    )  # fmt: skip
    port.apply_move(name, plan, user)
    return {"name": name, "status": plan.status, "giai_doan": plan.giai_doan}


def simulate_move(
    name: str, column: str, ket_qua: str = "", trang_thai: str = ""
) -> dict[str, Any]:
    """Không ghi: cho biết status đích hoặc lỗi guard."""
    check(MODULE, "read")
    user = frappe.session.user
    port = _port()
    card = port.get_card(name)
    plan = kb.plan_move(
        card.status, column, ket_qua=ket_qua, trang_thai=trang_thai,
        can_drag=port.can_write(name, user), current_giai_doan=card.giai_doan,
    )  # fmt: skip
    return {"name": name, "from": card.status, "status": plan.status, "giai_doan": plan.giai_doan}
