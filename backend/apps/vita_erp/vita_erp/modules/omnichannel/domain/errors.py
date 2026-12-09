"""Mã lỗi riêng của mod_omnichannel."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class SignatureError(VitaError):
    code = "ERR_OMNI_BAD_SIGNATURE"
    http_status = 403


class ChannelDisabledError(VitaError):
    code = "ERR_OMNI_CHANNEL_DISABLED"
    http_status = 403


class InboxStateError(VitaError):
    code = "ERR_OMNI_STATE"
    http_status = 409
