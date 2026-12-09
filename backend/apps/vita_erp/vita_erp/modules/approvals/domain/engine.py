"""Lõi Approval Engine (thuần): duyệt tuần tự/song song, quorum, chặn tự duyệt."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

from vita_erp.vita_core.errors import ApprovalError


class Mode(str, Enum):
    SEQUENTIAL = "SEQUENTIAL"
    PARALLEL = "PARALLEL"


class Status(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class Level:
    approvers: frozenset[str]
    quorum: int = 1

    def __post_init__(self) -> None:
        if not 1 <= self.quorum <= len(self.approvers):
            raise ApprovalError("quorum must be within 1..len(approvers)")


@dataclass(frozen=True)
class Flow:
    requester: str
    levels: tuple[Level, ...]
    mode: Mode = Mode.SEQUENTIAL
    # approvals[i] = tập người đã duyệt cấp i
    approvals: tuple[frozenset[str], ...] = ()
    current: int = 0
    status: Status = Status.PENDING

    def __post_init__(self) -> None:
        if not self.levels:
            raise ApprovalError("flow needs at least one level")
        for lv in self.levels:
            if lv.quorum > len(lv.approvers - {self.requester}):
                raise ApprovalError("quorum unreachable: requester cannot approve")
        if self.approvals and len(self.approvals) != len(self.levels):
            raise ApprovalError("approvals must match levels")
        if not self.approvals:
            object.__setattr__(self, "approvals", tuple(frozenset[str]() for _ in self.levels))


def level_done(flow: Flow, i: int) -> bool:
    return len(flow.approvals[i]) >= flow.levels[i].quorum


def decide(flow: Flow, user: str, approve: bool) -> Flow:
    """Áp một quyết định. Người tạo không bao giờ được duyệt (mọi cấp)."""
    if flow.status is not Status.PENDING:
        raise ApprovalError("flow already finished")
    if user == flow.requester:
        raise ApprovalError("requester cannot decide own document")
    if any(user in s for s in flow.approvals):
        raise ApprovalError("user already approved a level (four-eyes)")
    if flow.mode is Mode.SEQUENTIAL:
        idx = [flow.current] if user in flow.levels[flow.current].approvers else []
    else:
        idx = [
            i
            for i, lv in enumerate(flow.levels)
            if user in lv.approvers and not level_done(flow, i)
        ]
    if not idx:
        raise ApprovalError("user is not an eligible approver right now")
    idx = idx[:1]  # một người chỉ thỏa một cấp
    if not approve:
        return replace(flow, status=Status.REJECTED)
    approvals = list(flow.approvals)
    for i in idx:
        approvals[i] = approvals[i] | {user}
    nxt = replace(flow, approvals=tuple(approvals))
    if flow.mode is Mode.SEQUENTIAL:
        cur = flow.current
        if level_done(nxt, cur):
            if cur + 1 == len(flow.levels):
                return replace(nxt, status=Status.APPROVED)
            return replace(nxt, current=cur + 1)
        return nxt
    if all(level_done(nxt, i) for i in range(len(flow.levels))):
        return replace(nxt, status=Status.APPROVED)
    return nxt
