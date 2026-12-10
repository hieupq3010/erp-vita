"""Controller tối thiểu: kho token tích hợp (Zalo OA). Token nằm trường Password (mã hoá)."""

from __future__ import annotations

from frappe.model.document import Document  # type: ignore[import-not-found]


class VitaIntegrationToken(Document):
    pass
