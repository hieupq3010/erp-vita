"""Trang gắn SPA Vita ERP tại /vita/<path>.

Khách chưa đăng nhập bị chuyển về /login rồi quay lại đúng trang.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import frappe

from vita_erp.www._entry import ManifestError, load_manifest, resolve_entry

no_cache = 1

BUILD_DIR = Path(__file__).resolve().parent.parent / "public" / "vita"


def _json_for_script(data: dict) -> str:
    """JSON an toàn khi nhúng trong thẻ script: không để chuỗi nào đóng được thẻ."""
    return frappe.as_json(data).replace("</", "<\\/")


def get_context(context):
    if frappe.session.user == "Guest":
        req = frappe.local.request
        dest = req.path
        if req.query_string:
            dest += "?" + req.query_string.decode(errors="ignore")
        redirect = "/login?redirect-to=" + quote(dest, safe="/")
        frappe.local.flags.redirect_location = redirect
        raise frappe.Redirect

    context.no_cache = 1
    context.build_error = ""
    context.js = ""
    context.css = []
    try:
        manifest = load_manifest(BUILD_DIR)
        if manifest is None:
            context.build_error = "Webapp chưa build. Chạy: python scripts/build_webapp.py"
        else:
            entry = resolve_entry(manifest)
            context.js, context.css = entry["js"], entry["css"]
    except ManifestError as exc:
        context.build_error = f"Webapp build lỗi: {exc}. Chạy lại: python scripts/build_webapp.py"

    # Chỉ đưa vào trang thông tin tối thiểu, không có bí mật.
    boot = {"csrf": frappe.sessions.get_csrf_token(), "user": frappe.session.user}
    context.boot = _json_for_script(boot)
    # Giữ commit: get_csrf_token() chỉ ghi token vào phiên trong giao dịch, request GET của Frappe
    # không tự commit; thiếu bước này token lưu ở Redis nhưng mất ở bảng Sessions khi cache bị
    # đẩy ra,
    # và các lệnh POST đầu tiên của SPA bị CSRFTokenError. Trang desk của Frappe (www/app.py) làm
    # đúng vậy.
    frappe.db.commit()
    return context
