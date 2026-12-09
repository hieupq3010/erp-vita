"""Lỗi chuẩn của mod_hrm_comp (mã ERR_*)."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class TimesheetLockedError(VitaError):
    """Kỳ công đã chốt/khóa: không được ghi."""

    code = "ERR_TIMESHEET_LOCKED"
    http_status = 409


class TimesheetStateError(VitaError):
    code = "ERR_TIMESHEET_STATE"
    http_status = 409


class SupplementError(VitaError):
    """Bổ sung lần chấm không hợp lệ (thiếu lý do, ở tương lai...)."""

    code = "ERR_SUPPLEMENT_INVALID"
    http_status = 400


class CompRuleError(VitaError):
    """Rule lương thưởng sai cấu hình."""

    code = "ERR_COMP_RULE"
    http_status = 400


class CompRunClosedError(VitaError):
    code = "ERR_COMP_RUN_CLOSED"
    http_status = 409


class PolicyImmutableError(VitaError):
    """Phiên bản chính sách đã publish: bất biến."""

    code = "ERR_POLICY_IMMUTABLE"
    http_status = 409


class PolicyStateError(VitaError):
    code = "ERR_POLICY_STATE"
    http_status = 409


class PolicyNotApplicableError(VitaError):
    """Vị trí của nhân viên không thuộc diện phải đọc chính sách này."""

    code = "ERR_POLICY_NOT_APPLICABLE"
    http_status = 403
