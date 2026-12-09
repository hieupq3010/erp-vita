# ruff: noqa: E501
"""Đơn nghỉ phép: nhãn chuỗi duyệt, tiến trình duyệt, nút được phép theo trạng thái/vai trò. Hàm thuần."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

STEP_LABEL: dict[str, str] = {"TRUONG": "Trưởng phòng/nhóm", "HR": "HC-NS", "TGD": "Tổng giám đốc"}
SCOPES: frozenset[str] = frozenset({"mine", "waiting", "all"})
DRAFT, PENDING, APPROVED, REJECTED = "Draft", "Pending Approval", "Approved", "Rejected"


@dataclass(frozen=True)
class Step:
    code: str
    label: str
    state: str  # done | current | todo | rejected


def step_label(code: str) -> str:
    return STEP_LABEL.get(code, code)


def chain_progress(chain: Sequence[str], status: str, approved_steps: int = 0) -> tuple[Step, ...]:
    """Hiển thị chuỗi 3 cấp. Duyệt xong -> tất cả done; từ chối -> bước hiện tại rejected; nháp -> tất cả todo."""
    out: list[Step] = []
    for i, code in enumerate(chain):
        if status == APPROVED:
            st = "done"
        elif status == DRAFT:
            st = "todo"
        elif status == REJECTED:
            st = "done" if i < approved_steps else ("rejected" if i == approved_steps else "todo")
        else:
            st = "done" if i < approved_steps else ("current" if i == approved_steps else "todo")
        out.append(Step(code, step_label(code), st))
    return tuple(out)


@dataclass(frozen=True)
class RequestActions:
    edit: bool
    delete: bool
    submit: bool
    approve: bool
    cancel: bool


def request_actions(
    status: str, *, is_owner: bool, can_approve: bool, can_cancel: bool
) -> RequestActions:
    """Nháp: chủ sửa/xóa/gửi. Chờ duyệt: người có quyền duyệt (không phải chủ) duyệt; chủ huỷ. Đã duyệt: chủ huỷ nếu quyền."""
    if status == DRAFT:
        return RequestActions(
            edit=is_owner, delete=is_owner, submit=is_owner, approve=False, cancel=False
        )
    if status == PENDING:
        return RequestActions(
            False,
            False,
            False,
            approve=can_approve and not is_owner,
            cancel=is_owner and can_cancel,
        )
    if status == APPROVED:
        return RequestActions(False, False, False, False, cancel=is_owner and can_cancel)
    return RequestActions(False, False, False, False, False)


def can_delete_draft(status: str, is_owner: bool) -> bool:
    return status == DRAFT and is_owner
