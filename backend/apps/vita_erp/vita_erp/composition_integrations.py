"""Composition root cho "Kiểm tra kết nối" của 4 tích hợp ngoài.

`vita_core.integration_api` không import `modules.*`; nó nạp file này bằng importlib (giống
`composition_hrm_comp`). Mỗi bộ kiểm chỉ ĐỌC (không tạo/sửa dữ liệu nhà cung cấp) và trả mô tả ngắn
bước đã chạy; lỗi được phân loại và che secret bởi `integration_api`.
"""

from __future__ import annotations

from collections.abc import Callable

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationNotConfiguredError,
    IntegrationRejectedError,
)

DEFAULT_FACTORY = "vita_erp.composition_integrations:build_testers"

# Bộ kiểm: nhận cấu hình ĐÃ ĐỦ khoá, trả (các bước đã chạy, ghi chú). Ném IntegrationError nếu lỗi.
Tester = Callable[[pol.ResolvedConfig], tuple[tuple[str, ...], str]]


def _test_zalo(cfg: pol.ResolvedConfig) -> tuple[tuple[str, ...], str]:
    from vita_erp.modules.omnichannel.integrations.zalo_oa import ZaloOAClient
    from vita_erp.modules.omnichannel.services.zalo_token_store import FrappeTokenStore

    info = ZaloOAClient(cfg, FrappeTokenStore()).oa_info()
    name = str(info.get("name") or info.get("oa_id") or "")
    return ("token", "oa_info"), f"OA: {name}" if name else "OA phản hồi hợp lệ"


def _test_meta(cfg: pol.ResolvedConfig) -> tuple[tuple[str, ...], str]:
    from vita_erp.modules.omnichannel.integrations.meta_graph import MetaGraphClient

    info = MetaGraphClient(cfg).page_info()
    name = info.get("name") or info.get("id") or ""
    return ("page_info",), f"Page: {name}" if name else "Page phản hồi hợp lệ"


def _test_payos(cfg: pol.ResolvedConfig) -> tuple[tuple[str, ...], str]:
    """Không có API "ping" riêng: tra một lệnh không tồn tại. Khoá sai -> lỗi xác thực; khoá đúng ->
    PayOS báo không tìm thấy lệnh (được coi là đã xác thực)."""
    from vita_erp.modules.treasury.integrations.payos_http import PayOSClient

    try:
        PayOSClient(cfg).get_status("1")
    except IntegrationAuthError:
        raise
    except IntegrationRejectedError as e:
        return ("probe",), f"Khoá được chấp nhận (lệnh thử không tồn tại: {e})"
    return ("probe",), "PayOS phản hồi hợp lệ"


def _test_vietinvoice(cfg: pol.ResolvedConfig) -> tuple[tuple[str, ...], str]:
    from vita_erp.modules.einvoice.domain.provider import ProviderError
    from vita_erp.modules.einvoice.integrations.vietinvoice_http import VietinvoiceHttpProvider

    try:
        provider = VietinvoiceHttpProvider(cfg)
    except ProviderError as e:  # URL gốc sai/thiếu: lỗi cấu hình, không phải lỗi nhà cung cấp
        raise IntegrationNotConfiguredError(str(e), provider="vietinvoice") from e
    provider.check()
    return ("sign_in",), "Đăng nhập Vietinvoice thành công"


def build_testers() -> dict[str, Tester]:
    return {
        "zalo": _test_zalo,
        "meta": _test_meta,
        "payos": _test_payos,
        "vietinvoice": _test_vietinvoice,
    }
