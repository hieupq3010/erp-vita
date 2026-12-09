"""Lỗi chuẩn của quy trình kho. Mỗi lỗi mang `code` để FE/log xử lý đồng nhất."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class InventoryOpsError(VitaError):
    code = "ERR_INV_OPS"
    http_status = 409


class InvalidQuantityError(InventoryOpsError):
    code = "ERR_INV_QTY"
    http_status = 400


class NegativeStockError(InventoryOpsError):
    """Thao tác sẽ làm tồn âm: bị từ chối, không ghi một phần."""

    code = "ERR_NEGATIVE_STOCK"


class InvalidTransitionError(InventoryOpsError):
    code = "ERR_INV_TRANSITION"


class ReceiptValidationError(InventoryOpsError):
    code = "ERR_RECEIPT_INVALID"
    http_status = 400


class IssueValidationError(InventoryOpsError):
    code = "ERR_ISSUE_INVALID"
    http_status = 400


class SelfApprovalError(InventoryOpsError):
    """Người lập phiếu không được duyệt chính phiếu của mình."""

    code = "ERR_SELF_APPROVAL"
    http_status = 403


class StockPortUnavailableError(InventoryOpsError):
    """Port tồn kho là null-object (module đích tắt/chưa nối): không ghi sổ kho."""

    code = "ERR_STOCK_PORT_UNAVAILABLE"
    http_status = 503
