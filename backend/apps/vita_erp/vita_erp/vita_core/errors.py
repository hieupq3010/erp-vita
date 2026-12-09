"""Mã lỗi chuẩn của Vita. Mọi lỗi nghiệp vụ mang `code` để FE/log xử lý đồng nhất."""

from __future__ import annotations


class VitaError(Exception):
    code = "ERR_VITA"
    http_status = 400

    def __init__(self, message: str = "", *, correlation_id: str | None = None) -> None:
        super().__init__(message or self.code)
        self.correlation_id = correlation_id


class ModuleDisabledError(VitaError):
    code = "ERR_MODULE_DISABLED"
    http_status = 403


class PermissionDeniedError(VitaError):
    code = "ERR_PERMISSION_DENIED"
    http_status = 403


class InvariantViolation(VitaError):
    code = "ERR_INVARIANT"
    http_status = 500


class ApprovalError(VitaError):
    code = "ERR_APPROVAL"
    http_status = 409


class DuplicateApprovalError(ApprovalError):
    """Chứng từ đã có phiếu duyệt đang mở: không tạo phiếu thứ hai."""

    code = "ERR_DUPLICATE_APPROVAL"
    http_status = 409


class NoApproverError(ApprovalError):
    """Một cấp duyệt không có người duyệt cụ thể: không tạo luồng không ai duyệt được."""

    code = "ERR_NO_APPROVER"
    http_status = 409


class InsufficientStockError(VitaError):
    """Tồn khả dụng không đủ để giữ chỗ (không giữ một phần)."""

    code = "ERR_INSUFFICIENT_STOCK"
    http_status = 409


class CoreModuleLockedError(VitaError):
    """mod_core luôn bật: mọi yêu cầu tắt đều bị từ chối."""

    code = "ERR_CORE_MODULE_LOCKED"
    http_status = 409


class UnknownModuleError(VitaError):
    code = "ERR_UNKNOWN_MODULE"
    http_status = 400


class InvalidGrantError(VitaError):
    """Dữ liệu ma trận quyền sai (module/hành động/phạm vi không hợp lệ)."""

    code = "ERR_INVALID_GRANT"
    http_status = 400


class InvalidArgumentError(VitaError):
    code = "ERR_BAD_ARGUMENT"
    http_status = 400


class NotFoundError(VitaError):
    """Chứng từ tham chiếu không tồn tại (không tiết lộ chứng từ của người khác)."""

    code = "ERR_NOT_FOUND"
    http_status = 404


class ReservationConflictError(VitaError):
    """Chứng từ đã giữ chỗ cùng mặt hàng/kho với số lượng khác: phải trả chỗ cũ trước."""

    code = "ERR_RESERVATION_CONFLICT"
    http_status = 409
