"""RBAC theo vị trí + Data Scope. Hàm quyết định thuần, deny-by-default."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from .registry import effective_state

ACTIONS: tuple[str, ...] = (
    "read", "create", "write", "delete", "submit", "cancel", "approve",
    "export", "print", "view_cost_margin", "override_price", "lock_unlock", "manage_config",
    "edit_profile", "comment",
)  # fmt: skip


class Scope(str, Enum):
    OWN_ONLY = "OWN_ONLY"
    DEPARTMENT = "DEPARTMENT"
    APPROVER_QUEUE = "APPROVER_QUEUE"
    BRANCH_WAREHOUSE = "BRANCH_WAREHOUSE"
    COMPANY_ALL = "COMPANY_ALL"


@dataclass(frozen=True)
class Grant:
    module: str
    action: str
    scopes: frozenset[Scope]


@dataclass(frozen=True)
class User:
    id: str
    positions: frozenset[str]
    departments: frozenset[str] = frozenset()
    branches: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Record:
    owner: str
    department: str | None = None
    branch: str | None = None
    pending_approvers: frozenset[str] = field(default_factory=lambda: frozenset[str]())


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str  # OK | ERR_MODULE_DISABLED | NO_PERMISSION | OUT_OF_SCOPE | SELF_APPROVAL


Matrix = Mapping[str, tuple[Grant, ...]]  # position -> grants


def _matches(scope: Scope, user: User, rec: Record) -> bool:
    if scope is Scope.COMPANY_ALL:
        return True
    if scope is Scope.OWN_ONLY:
        return rec.owner == user.id
    if scope is Scope.DEPARTMENT:
        return rec.department is not None and rec.department in user.departments
    if scope is Scope.BRANCH_WAREHOUSE:
        return rec.branch is not None and rec.branch in user.branches
    return user.id in rec.pending_approvers  # APPROVER_QUEUE


def decide(
    user: User,
    matrix: Matrix,
    requested_modules: Mapping[str, bool],
    module: str,
    action: str,
    record: Record | None = None,
) -> Decision:
    if not effective_state(requested_modules).get(module, False):
        return Decision(False, "ERR_MODULE_DISABLED")
    scopes: set[Scope] = set()
    for pos in user.positions:
        for g in matrix.get(pos, ()):
            if g.module == module and g.action == action:
                scopes |= g.scopes
    if not scopes:
        return Decision(False, "NO_PERMISSION")
    if record is None:
        return Decision(True, "OK")
    if action == "approve" and record.owner == user.id:
        return Decision(False, "SELF_APPROVAL")
    if any(_matches(s, user, record) for s in scopes):
        return Decision(True, "OK")
    return Decision(False, "OUT_OF_SCOPE")
