"""Mã lỗi chuẩn của luồng Thầu/MOQ (G072)."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class AlreadyAllocatedError(VitaError):
    code = "ERR_ALREADY_ALLOCATED"
    http_status = 409


class DemandStateError(VitaError):
    """Thao tác không hợp lệ với trạng thái hiện tại của dòng nhu cầu mua."""

    code = "ERR_DEMAND_STATE"
    http_status = 409


class PoolStateError(VitaError):
    """Rổ gom không đủ điều kiện (đã khoá, thiếu MOQ/MOV, đối tác chưa xác nhận...)."""

    code = "ERR_POOL_STATE"
    http_status = 409


class AiUnavailableError(VitaError):
    """AI tắt (kill-switch/ngân sách) hoặc module ai_copilot tắt: không gọi, không giả kết quả."""

    code = "ERR_AI_UNAVAILABLE"
    http_status = 409
