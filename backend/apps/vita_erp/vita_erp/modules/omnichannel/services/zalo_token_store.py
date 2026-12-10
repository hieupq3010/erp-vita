"""Kho token Zalo OA trên DocType `Vita Integration Token` (ORM Frappe).

- Token nằm trường Password (mã hoá trong `__Auth`); chỉ đọc/ghi qua `frappe.utils.password`.
- `locked()` khoá HÀNG (SELECT ... FOR UPDATE) nên hai worker không cùng làm mới: refresh token của
  Zalo dùng một lần, tiêu thụ hai lần là mất token.
- `save()` commit ngay: token mới đã được Zalo cấp, nếu giao dịch của request sau đó bị rollback thì
  refresh token cũ (đã bị tiêu thụ) sẽ không dùng lại được.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import frappe  # type: ignore[import-not-found]

from ..domain.zalo_oa import TokenSet

DT = "Vita Integration Token"


class FrappeTokenStore:
    def __init__(self, provider: str = "zalo") -> None:
        self._name = provider

    def _ensure_row(self) -> None:
        if not frappe.db.exists(DT, self._name):
            frappe.get_doc({"doctype": DT, "provider": self._name}).insert(
                ignore_permissions=True, ignore_if_duplicate=True
            )

    @contextmanager
    def locked(self) -> Iterator[None]:
        self._ensure_row()
        frappe.db.get_value(DT, self._name, "name", for_update=True)
        yield

    def load(self) -> TokenSet | None:
        from frappe.utils.password import get_decrypted_password  # type: ignore[import-not-found]

        if not frappe.db.exists(DT, self._name):
            return None
        access = get_decrypted_password(DT, self._name, "access_token", raise_exception=False)
        refresh = get_decrypted_password(DT, self._name, "refresh_token", raise_exception=False)
        if not access and not refresh:
            return None
        expires = int(frappe.db.get_value(DT, self._name, "expires_at") or 0)
        return TokenSet(str(access or ""), str(refresh or ""), expires)

    def save(self, tokens: TokenSet) -> None:
        from frappe.utils.password import set_encrypted_password  # type: ignore[import-not-found]

        self._ensure_row()
        set_encrypted_password(DT, self._name, tokens.access_token, "access_token")
        set_encrypted_password(DT, self._name, tokens.refresh_token, "refresh_token")
        frappe.db.set_value(
            DT,
            self._name,
            {"expires_at": tokens.expires_at, "refreshed_at": frappe.utils.now_datetime()},
        )
        frappe.db.commit()  # refresh token cũ đã bị tiêu thụ; phải giữ token mới
