"""Mã lỗi riêng của mod_treasury (kế thừa VitaError để API chuyển HTTP đồng nhất)."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class InsufficientFundsError(VitaError):
    code = "ERR_TREASURY_INSUFFICIENT_FUNDS"
    http_status = 409


class VoucherStateError(VitaError):
    code = "ERR_TREASURY_STATE"
    http_status = 409


class SelfApprovalError(VitaError):
    code = "ERR_TREASURY_SELF_APPROVAL"
    http_status = 403


class AllocationError(VitaError):
    code = "ERR_TREASURY_ALLOCATION"
    http_status = 409


class SignatureError(VitaError):
    code = "ERR_TREASURY_BAD_SIGNATURE"
    http_status = 400
