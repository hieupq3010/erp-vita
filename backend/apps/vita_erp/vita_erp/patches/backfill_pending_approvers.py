"""Điền cột `pending_approvers` cho phiếu duyệt còn mở tạo trước khi có phạm vi APPROVER_QUEUE."""

from __future__ import annotations


def execute() -> None:
    from vita_erp.modules.approvals.services.approval_service import backfill_pending_approvers

    backfill_pending_approvers()
