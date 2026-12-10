# pyright: basic
"""API Settings cho tích hợp ngoài (Zalo/Meta/PayOS/Vietinvoice). Chỉ System Manager.

- `get_integrations`: chế độ, từng tích hợp có đủ khoá chưa (CHỈ tên khoá, KHÔNG giá trị),
  module liên quan bật hay tắt, kết quả kiểm tra gần nhất.
- `test_integration_connection(provider)`: thiếu khoá = NOT_CONFIGURED, không giả OK:
  đủ khoá -> gọi bộ kiểm chỉ-đọc của nhà cung cấp; kết quả đã che secret, kèm correlation ID.
- `set_integration_mode(mode)`: đổi SANDBOX/PRODUCTION (có audit). Secret không bao giờ qua API này.
"""

from __future__ import annotations

import importlib
import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api
from . import integration_policy as pol
from .errors import InvalidArgumentError
from .integration_http import IntegrationError, error_kind
from .integration_runtime import load_config, mode_source
from .observability import get_request_id, new_request_id

TESTER_FACTORY = "vita_erp.composition_integrations:build_testers"
_CACHE_PREFIX = "vita_integration_last_test:"
_LAST_TTL = 7 * 24 * 3600


def _testers() -> dict[str, Any]:
    module_name, _, attr = TESTER_FACTORY.partition(":")
    return getattr(importlib.import_module(module_name), attr)()


def _module_flags(spec: pol.ProviderSpec) -> list[dict[str, Any]]:
    requested = frappe_api.requested_modules()
    return [{"id": m, "enabled": bool(requested.get(m, False))} for m in spec.modules]


def _fields(spec: pol.ProviderSpec, cfg: pol.ResolvedConfig) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in spec.fields:
        name = pol.env_name(f, cfg.mode)
        out.append(
            {
                "key": name,
                "label": f.label,
                "secret": f.secret,
                "required": f.required,
                "present": bool(cfg.values.get(f.name)),
            }
        )
    return out


def _last(provider: str) -> dict[str, Any] | None:
    return frappe.cache().get_value(_CACHE_PREFIX + provider)


def get_integrations_state() -> dict[str, Any]:
    providers: list[dict[str, Any]] = []
    for spec in pol.PROVIDERS:
        cfg = load_config(spec.id)
        providers.append(
            {
                "id": spec.id,
                "label": spec.label,
                "doc": spec.doc,
                "mode": cfg.mode,
                "configured": cfg.configured,
                "missing": list(cfg.missing),
                "fields": _fields(spec, cfg),
                "modules": _module_flags(spec),
                "last_test": _last(spec.id),
            }
        )
    return {
        "mode": pol.parse_mode(frappe_api.get_setting(pol.MODE_KEY)),
        "mode_source": mode_source(),
        "providers": providers,
    }


def run_connection_test(provider: str) -> pol.ConnectionReport:
    """Chạy kiểm tra (không kiểm quyền: lớp whitelisted lo). Không ném lỗi nhà cung cấp ra ngoài."""
    try:
        spec = pol.get_provider_spec(provider)
    except KeyError as e:
        raise InvalidArgumentError(f"Tích hợp không hỗ trợ: {provider}") from e
    cid = get_request_id() or new_request_id()
    cfg = load_config(spec.id)
    if not cfg.configured:
        return pol.not_configured_report(cfg, cid)
    tester = _testers().get(spec.id)
    if tester is None:
        return pol.ConnectionReport(
            spec.id,
            cfg.mode,
            pol.ST_ERROR,
            False,
            "Chưa có bộ kiểm tra cho tích hợp này",
            correlation_id=cid,
        )
    started = time.monotonic()
    try:
        checked, note = tester(cfg)
    except IntegrationError as e:
        kind = error_kind(e)
        status = (
            pol.ST_NOT_CONFIGURED
            if e.code == "ERR_INTEGRATION_NOT_CONFIGURED"
            else pol.kind_to_status(kind)
        )
        return pol.ConnectionReport(
            spec.id,
            cfg.mode,
            status,
            False,
            str(e),
            latency_ms=int((time.monotonic() - started) * 1000),
            correlation_id=e.correlation_id or cid,
        )
    except Exception as e:  # lỗi lạ: không lộ chi tiết, chỉ loại lỗi + ref; chi tiết vào Error Log
        frappe.log_error(
            title=f"Vita integration test {spec.id} ref {cid}", message=frappe.get_traceback()
        )
        return pol.ConnectionReport(
            spec.id,
            cfg.mode,
            pol.ST_ERROR,
            False,
            f"Lỗi nội bộ khi kiểm tra ({type(e).__name__})",
            latency_ms=int((time.monotonic() - started) * 1000),
            correlation_id=cid,
        )
    return pol.ConnectionReport(
        spec.id,
        cfg.mode,
        pol.ST_OK,
        True,
        note,
        latency_ms=int((time.monotonic() - started) * 1000),
        correlation_id=cid,
        checked=tuple(checked),
    )


@frappe.whitelist()
@frappe_api.map_errors
def get_integrations() -> dict[str, Any]:
    frappe_api.require_admin()
    return get_integrations_state()


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def test_integration_connection(provider: str) -> dict[str, Any]:
    frappe_api.require_admin()
    report = run_connection_test(str(provider))
    data = report.to_dict()
    data["checked_at"] = str(frappe.utils.now_datetime())
    frappe.cache().set_value(_CACHE_PREFIX + report.provider, data, expires_in_sec=_LAST_TTL)
    frappe_api.write_audit(
        "Vita ERP Settings",
        "Vita ERP Settings",
        "integration_test",
        {"provider": report.provider, "mode": report.mode, "status": report.status},
    )
    return data


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def set_integration_mode(mode: str) -> dict[str, Any]:
    frappe_api.require_admin()
    text = str(mode or "").strip().upper()
    if text not in pol.MODES:
        raise InvalidArgumentError("mode phải là SANDBOX hoặc PRODUCTION")
    before = pol.parse_mode(frappe_api.get_setting(pol.MODE_KEY))
    frappe.db.set_single_value("Vita ERP Settings", pol.MODE_KEY, text)
    frappe_api.write_audit(
        "Vita ERP Settings",
        "Vita ERP Settings",
        "set_integration_mode",
        {"from": before, "to": text},
    )
    return get_integrations_state()
