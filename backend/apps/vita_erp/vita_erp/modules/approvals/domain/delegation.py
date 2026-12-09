"""Ủy quyền có thời hạn + trạng thái chờ CEO ở T5 (không auto-approve, không bỏ qua T5)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from vita_erp.vita_core.errors import ApprovalError

from .engine import Flow, Status, level_done

PENDING_CEO_T5 = "PENDING_CEO_T5"


@dataclass(frozen=True)
class Delegation:
    delegator: str
    delegate: str
    valid_from: datetime
    valid_to: datetime

    def __post_init__(self) -> None:
        if self.valid_to <= self.valid_from:
            raise ApprovalError("delegation window is empty")
        if self.delegate == self.delegator:
            raise ApprovalError("cannot delegate to self")

    def active(self, now: datetime) -> bool:
        return self.valid_from <= now < self.valid_to


@dataclass(frozen=True)
class AuditEntry:
    actor: str
    acted_for: str
    approve: bool
    at: datetime
    via_delegation: bool


def find_seat(
    flow: Flow, actor: str, delegations: Sequence[Delegation], now: datetime
) -> str | None:
    """Người đang ngồi ghế duyệt hiện tại mà `actor` được phép thay (hoặc chính actor)."""
    if actor == flow.requester:
        return None
    level = flow.levels[flow.current]
    if actor in level.approvers:
        return actor
    for d in delegations:
        if d.delegate == actor and d.active(now) and d.delegator in level.approvers:
            if d.delegator in flow.approvals[flow.current]:
                continue
            return d.delegator
    return None


def decide_with_delegation(
    flow: Flow,
    actor: str,
    approve: bool,
    delegations: Sequence[Delegation],
    now: datetime,
    prior_actors: frozenset[str] = frozenset(),
) -> tuple[Flow, AuditEntry]:
    """Duyệt tuần tự; actor có thể là người được ủy quyền, mỗi actor chỉ duyệt một lần."""
    if flow.status is not Status.PENDING:
        raise ApprovalError("flow already finished")
    if actor == flow.requester:
        raise ApprovalError("requester cannot decide own document")
    if actor in prior_actors or any(actor in s for s in flow.approvals):
        raise ApprovalError("actor already acted on this flow (four-eyes)")
    seat = find_seat(flow, actor, delegations, now)
    if seat is None:
        raise ApprovalError("actor is not an eligible approver or active delegate")
    if seat == flow.requester:
        raise ApprovalError("delegate cannot act for the requester")
    audit = AuditEntry(actor, seat, approve, now, seat != actor)
    if not approve:
        return replace(flow, status=Status.REJECTED), audit
    approvals = list(flow.approvals)
    approvals[flow.current] = approvals[flow.current] | {seat}
    nxt = replace(flow, approvals=tuple(approvals))
    if level_done(nxt, flow.current):
        if flow.current + 1 == len(flow.levels):
            return replace(nxt, status=Status.APPROVED), audit
        return replace(nxt, current=flow.current + 1), audit
    return nxt, audit


@dataclass(frozen=True)
class T5State:
    state: str  # PENDING_CEO_T5 | APPROVED | REJECTED | IN_PROGRESS
    reminder_due: bool
    can_execute: bool


def t5_state(
    flow: Flow,
    t5_index: int,
    now: datetime,
    sla_deadline: datetime,
    allow_post_approval: bool = False,
) -> T5State:
    """Quá SLA chỉ sinh nhắc nhở. Không bao giờ tự duyệt hoặc nhảy qua T5."""
    if flow.status is Status.APPROVED:
        return T5State("APPROVED", False, True)
    if flow.status is Status.REJECTED:
        return T5State("REJECTED", False, False)
    if flow.current == t5_index:
        return T5State(PENDING_CEO_T5, now > sla_deadline, allow_post_approval)
    return T5State("IN_PROGRESS", False, False)
