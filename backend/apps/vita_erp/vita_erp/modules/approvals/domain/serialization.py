"""Tuần tự hoá Flow + logic quyết định thuần cho lớp services (không import frappe)."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from vita_erp.vita_core.errors import ApprovalError, NoApproverError

from .delegation import PENDING_CEO_T5, AuditEntry, Delegation, find_seat, t5_state
from .engine import Flow, Level, Mode, Status
from .pending import pending_approvers

PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"


def flow_to_json(flow: Flow) -> str:
    return json.dumps(
        {
            "requester": flow.requester,
            "mode": flow.mode.value,
            "current": flow.current,
            "status": flow.status.value,
            "levels": [
                {"approvers": sorted(lv.approvers), "quorum": lv.quorum} for lv in flow.levels
            ],
            "approvals": [sorted(s) for s in flow.approvals],
        },
        sort_keys=True,
    )


def flow_from_json(text: str) -> Flow:
    try:
        d = json.loads(text)
        levels = tuple(
            Level(frozenset(str(a) for a in lv["approvers"]), int(lv["quorum"]))
            for lv in d["levels"]
        )
        approvals = tuple(frozenset(str(a) for a in s) for s in d["approvals"])
        return Flow(
            requester=str(d["requester"]),
            levels=levels,
            mode=Mode(d["mode"]),
            approvals=approvals,
            current=int(d["current"]),
            status=Status(d["status"]),
        )
    except ApprovalError:
        raise
    except (ValueError, KeyError, TypeError) as e:
        raise ApprovalError(f"invalid flow_json: {e}") from e


def levels_from_spec(spec: Sequence[Any]) -> tuple[Level, ...]:
    """Mỗi phần tử: danh sách user (quorum=1) hoặc {"approvers": [...], "quorum": n}."""
    out: list[Level] = []
    for item in spec:
        if isinstance(item, Mapping):
            approvers = [str(a) for a in item["approvers"]]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            out.append(Level(frozenset(approvers), int(item.get("quorum", 1))))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        else:
            out.append(Level(frozenset(str(a) for a in item), 1))
    if not out:
        raise ApprovalError("flow needs at least one level")
    return tuple(out)


def resolve_level_specs(
    spec: Sequence[Any],
    requester: str,
    resolve: Callable[[str, str], Collection[str]],
    is_user: Callable[[str], bool],
) -> list[dict[str, Any]]:
    """Cấp duyệt cấu hình (tên vai trò/vị trí hoặc user id) -> danh sách user cụ thể mỗi cấp.

    Mỗi phần tử spec: chuỗi (một tên), danh sách tên, hoặc {"approvers": [...], "quorum": n}.
    Tên là user id (`is_user`) thì giữ nguyên; còn lại gọi `resolve(tên, requester)`. Người yêu cầu
    luôn bị loại khỏi mọi cấp (cấp cuối T5 không bao giờ có chính người tạo). Cấp rỗng ->
    NoApproverError: không tạo luồng không ai duyệt được. Quorum bị kẹp về số người tìm được.
    """
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(spec):
        quorum = 1
        if isinstance(item, Mapping):
            names = [str(a) for a in item["approvers"]]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            quorum = int(item.get("quorum", 1))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        elif isinstance(item, str):
            names = [item]
        else:
            names = [str(a) for a in item]
        users: set[str] = set()
        for name in names:
            users.update([name] if is_user(name) else (str(u) for u in resolve(name, requester)))
        users.discard(requester)
        if not users:
            raise NoApproverError(f"no approver for level {idx + 1} ({', '.join(names)})")
        out.append({"approvers": sorted(users), "quorum": max(1, min(quorum, len(users)))})
    return out


def sla_deadline(now: datetime, sla_hours: int) -> datetime:
    if sla_hours <= 0:
        raise ApprovalError("sla_hours must be positive")
    return now + timedelta(hours=sla_hours)


def request_status(
    flow: Flow,
    now: datetime,
    deadline: datetime,
    allow_post_approval: bool = False,
) -> str:
    """Trạng thái cột `status`. CEO = cấp cuối (T5): chờ CEO thì PENDING_CEO_T5."""
    st = t5_state(flow, len(flow.levels) - 1, now, deadline, allow_post_approval)
    if st.state == PENDING_CEO_T5:
        return PENDING_CEO_T5
    if st.state in (APPROVED, REJECTED):
        return st.state
    return PENDING


def audit_append(audit_json: str | None, entry: AuditEntry) -> str:
    try:
        loaded: Any = json.loads(audit_json) if audit_json else []
    except ValueError as e:
        raise ApprovalError("invalid audit_json") from e
    if not isinstance(loaded, list):
        raise ApprovalError("invalid audit_json")
    rows: list[Any] = list(loaded)  # pyright: ignore[reportUnknownArgumentType]
    rows.append(
        {
            "actor": entry.actor,
            "acted_for": entry.acted_for,
            "approve": entry.approve,
            "at": entry.at.isoformat(),
            "via_delegation": entry.via_delegation,
        }
    )
    return json.dumps(rows)


OPEN_STATUSES: tuple[str, ...] = (PENDING, PENDING_CEO_T5)


def cancel_open_request(
    status: str, audit_json: str | None, actor: str, reason: str, now: datetime
) -> tuple[str, str] | None:
    """Đóng một phiếu duyệt vì chứng từ gốc bị huỷ: (trạng thái mới, audit_json mới).

    Từ vựng trạng thái hiện có không có CANCELLED nên đóng bằng REJECTED, lý do nằm ở dòng audit
    (`cancelled: true`). Phiếu không còn mở (APPROVED/REJECTED) -> None: giữ nguyên, idempotent.
    """
    if status not in OPEN_STATUSES:
        return None
    try:
        loaded: Any = json.loads(audit_json) if audit_json else []
    except ValueError as e:
        raise ApprovalError("invalid audit_json") from e
    if not isinstance(loaded, list):
        raise ApprovalError("invalid audit_json")
    rows: list[Any] = list(loaded)  # pyright: ignore[reportUnknownArgumentType]
    rows.append(
        {
            "actor": actor,
            "acted_for": actor,
            "approve": False,
            "at": now.isoformat(),
            "via_delegation": False,
            "cancelled": True,
            "reason": reason,
        }
    )
    return REJECTED, json.dumps(rows)


def prior_actors(audit_json: str | None) -> frozenset[str]:
    if not audit_json:
        return frozenset()
    try:
        rows = json.loads(audit_json)
    except ValueError as e:
        raise ApprovalError("invalid audit_json") from e
    return frozenset(str(r["actor"]) for r in rows)


def in_queue(flow: Flow, user: str, delegations: Sequence[Delegation], now: datetime) -> bool:
    """Yêu cầu nằm trong hàng đợi của user (trực tiếp hoặc qua uỷ quyền còn hiệu lực)."""
    if flow.status is not Status.PENDING:
        return False
    if any(user in s for s in flow.approvals):
        return False
    return find_seat(flow, user, delegations, now) is not None


def reminder_recipients(flow: Flow) -> list[str]:
    """Người ở cấp hiện tại chưa duyệt (nhận nhắc nhở SLA)."""
    if flow.status is not Status.PENDING:
        return []
    if flow.mode is Mode.PARALLEL:
        return sorted(pending_approvers(flow))
    done = flow.approvals[flow.current]
    return sorted(flow.levels[flow.current].approvers - done - {flow.requester})
