"""Controller tối thiểu: quy tắc nằm ở vita_core/push.py và push_api.py."""

from __future__ import annotations

from frappe.model.document import Document  # type: ignore[import-not-found]


class VitaPushSubscription(Document):
    pass
