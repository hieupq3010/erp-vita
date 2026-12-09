"""Kho Chính sách nội bộ: phiên bản bất biến sau publish + xác nhận đã đọc theo vị trí.

Thiết kế mới theo prompt (nguồn hynozen không có "policy" độc lập ngoài Channel Policy).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum

from vita_erp.vita_core.invariants import assert_invariant

from .errors import PolicyImmutableError, PolicyNotApplicableError, PolicyStateError


class PolicyStatus(str, Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    RETIRED = "RETIRED"


@dataclass(frozen=True)
class PolicyVersion:
    policy_code: str
    version: int
    title: str
    body: str
    required_positions: frozenset[str]
    status: PolicyStatus = PolicyStatus.DRAFT
    content_hash: str = ""
    published_at: datetime | None = None
    effective_from: date | None = None


def content_digest(title: str, body: str, required_positions: frozenset[str]) -> str:
    payload = json.dumps(
        {"t": title, "b": body, "p": sorted(required_positions)}, ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def new_draft(
    policy_code: str,
    previous: PolicyVersion | None,
    title: str,
    body: str,
    required_positions: frozenset[str],
) -> PolicyVersion:
    """Bản nháp mới = phiên bản kế tiếp (không bao giờ sửa đè bản đã publish)."""
    if not policy_code.strip():
        raise ValueError("policy_code required")
    if previous is not None and previous.policy_code != policy_code:
        raise ValueError("previous belongs to another policy")
    n = 1 if previous is None else previous.version + 1
    return PolicyVersion(policy_code, n, title.strip(), body, required_positions)


def edit_draft(
    v: PolicyVersion, title: str, body: str, required_positions: frozenset[str]
) -> PolicyVersion:
    if v.status is not PolicyStatus.DRAFT:
        raise PolicyImmutableError(f"{v.policy_code} v{v.version} is {v.status.value}")
    return replace(v, title=title.strip(), body=body, required_positions=required_positions)


def publish(v: PolicyVersion, at: datetime, effective_from: date | None = None) -> PolicyVersion:
    """DRAFT -> PUBLISHED, khóa nội dung bằng hash. Cần tiêu đề, nội dung và >= 1 vị trí."""
    if v.status is not PolicyStatus.DRAFT:
        raise PolicyStateError(f"cannot publish from {v.status.value}")
    if not v.title or not v.body.strip() or not v.required_positions:
        raise PolicyStateError("title, body and required positions are required")
    digest = content_digest(v.title, v.body, v.required_positions)
    return replace(
        v, status=PolicyStatus.PUBLISHED, content_hash=digest, published_at=at,
        effective_from=effective_from or at.date(),
    )  # fmt: skip


def retire(v: PolicyVersion) -> PolicyVersion:
    if v.status is not PolicyStatus.PUBLISHED:
        raise PolicyStateError(f"cannot retire from {v.status.value}")
    return replace(v, status=PolicyStatus.RETIRED)


def verify_integrity(v: PolicyVersion) -> bool:
    """Bản đã publish phải còn nguyên nội dung (hash khớp)."""
    if v.status is PolicyStatus.DRAFT:
        return True
    return v.content_hash == content_digest(v.title, v.body, v.required_positions)


def current_version(versions: Sequence[PolicyVersion]) -> PolicyVersion | None:
    """Bản PUBLISHED có số cao nhất (tối đa một bản hiệu lực)."""
    pub = [v for v in versions if v.status is PolicyStatus.PUBLISHED]
    return max(pub, key=lambda v: v.version) if pub else None


# ---- Xác nhận đã đọc ----


@dataclass(frozen=True)
class Ack:
    policy_code: str
    version: int
    employee: str
    position: str
    content_hash: str
    at: datetime


AckKey = tuple[str, int, str]  # (policy_code, version, employee)


def ack_key(v: PolicyVersion, employee: str) -> AckKey:
    return (v.policy_code, v.version, employee)


def acknowledge(
    acks: Mapping[AckKey, Ack],
    v: PolicyVersion,
    employee: str,
    positions: frozenset[str],
    at: datetime,
) -> tuple[dict[AckKey, Ack], bool]:
    """Idempotent: xác nhận lại không tạo bản ghi mới (giữ thời điểm đầu). Trả (acks, created)."""
    if v.status is not PolicyStatus.PUBLISHED:
        raise PolicyStateError("only a published version can be acknowledged")
    matched = sorted(positions & v.required_positions)
    if not matched:
        raise PolicyNotApplicableError("position not required to read this policy")
    out = dict(acks)
    key = ack_key(v, employee)
    if key in out:
        return out, False
    out[key] = Ack(v.policy_code, v.version, employee, matched[0], v.content_hash, at)
    assert_invariant(len(out) == len(acks) + 1, "policy.ack_added_once")
    return out, True


@dataclass(frozen=True)
class EmployeeRef:
    id: str
    positions: frozenset[str]
    active: bool = True


@dataclass(frozen=True)
class UnreadReport:
    policy_code: str
    version: int
    required: int
    read: int
    unread: tuple[str, ...]
    by_position: Mapping[str, int]  # vị trí -> số người chưa đọc

    @property
    def percent_read(self) -> int:
        return 100 if self.required == 0 else self.read * 100 // self.required


def unread_report(
    v: PolicyVersion, employees: Sequence[EmployeeRef], acks: Mapping[AckKey, Ack]
) -> UnreadReport:
    """Ai chưa đọc bản `v`: nhân viên đang làm việc có vị trí thuộc diện bắt buộc, chưa có Ack."""
    applicable = [e for e in employees if e.active and e.positions & v.required_positions]
    unread = [e for e in applicable if ack_key(v, e.id) not in acks]
    by_pos: dict[str, int] = {}
    for e in unread:
        for p in sorted(e.positions & v.required_positions):
            by_pos[p] = by_pos.get(p, 0) + 1
    assert_invariant(len(unread) <= len(applicable), "policy.unread_le_required")
    return UnreadReport(
        v.policy_code, v.version, len(applicable), len(applicable) - len(unread),
        tuple(sorted(e.id for e in unread)), by_pos,
    )  # fmt: skip
