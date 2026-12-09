"""Câu SQL khoá hàng (thuần): luôn `ORDER BY name` + `FOR UPDATE` để thứ tự khoá cố định.

Hai giao dịch cùng khoá một tập dòng theo cùng thứ tự thì không thể chờ vòng tròn (deadlock).
Quy ước dùng: khoá TRƯỚC, đọc tồn/đã giữ SAU, trong cùng giao dịch.
"""

from __future__ import annotations

import re

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOCTYPE = re.compile(r"[A-Za-z][A-Za-z0-9 _-]*")


def lock_rows_sql(doctype: str, where_column: str) -> str:
    """`select name from tab<doctype> where <col> = %s order by name for update`.

    Tên DocType/cột kiểm bằng regex (không nhận từ người dùng, chỉ chặn lỗi gõ nhầm làm hỏng SQL).
    """
    if not _DOCTYPE.fullmatch(doctype) or not _IDENT.fullmatch(where_column):
        raise ValueError("invalid doctype or column for lock query")
    return f"select name from `tab{doctype}` where `{where_column}` = %s order by name for update"  # noqa: S608


LOCK_BATCHES_OF_ITEM = lock_rows_sql("Batch", "item")
LOCK_RESERVATIONS_OF_DOC = lock_rows_sql("Vita Stock Reservation", "reserved_for")

# Chuyển trạng thái giữ chỗ (trả/tiêu thụ): phải đọc `status` NGAY trong câu khoá (đọc hiện tại) để
# không chuyển nhầm dòng đã CONSUMED/RELEASED bởi giao dịch khác (thiếu cột này thì mọi dòng bị coi
# là còn RESERVED và một dòng đã tiêu thụ có thể bị đổi thành RELEASED).
LOCK_RESERVATIONS_OF_DOC_WITH_STATUS = (
    "select name, status from `tabVita Stock Reservation` "
    "where `reserved_for` = %s order by name for update"
)


# ---- Đọc tồn lô: hỗ trợ cả SLE.batch_no trực tiếp lẫn Serial and Batch Bundle (ERPNext v15) ----
#
# ERPNext v15 ghi nhập/xuất hàng có lô qua Serial and Batch Bundle: Stock Ledger Entry có
# `serial_and_batch_bundle` và `batch_no` có thể rỗng; số lượng từng lô nằm ở
# `tabSerial and Batch Entry` (parent = bundle). GIẢ ĐỊNH CẦN CI XÁC NHẬN: `qty` của Serial and
# Batch Entry đã mang dấu (nhập dương, xuất âm) trên v15, cộng thẳng được như `actual_qty`.
# Nhánh 1 giữ đường cũ (SLE ghi `batch_no` trực tiếp: dữ liệu v14 và các test cũ); nhánh 2 chỉ lấy
# SLE không có `batch_no` để không đếm trùng một dòng có cả hai.
# Lọc mặt hàng nằm TRONG từng nhánh (cần 2 tham số `item`) để không vật chất hoá cả sổ kho.
BATCH_MOVEMENTS_OF_ITEM = (
    "(select sle.warehouse as warehouse, sle.batch_no as batch_no, sle.actual_qty as qty "
    "from `tabStock Ledger Entry` sle "
    "where sle.item_code = %s and sle.is_cancelled = 0 and ifnull(sle.batch_no, '') != '' "
    "union all "
    "select sle.warehouse as warehouse, sbe.batch_no as batch_no, sbe.qty as qty "
    "from `tabStock Ledger Entry` sle "
    "join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle "
    "where sle.item_code = %s and sle.is_cancelled = 0 and ifnull(sle.batch_no, '') = '' "
    "and ifnull(sle.serial_and_batch_bundle, '') != '' and ifnull(sbe.batch_no, '') != '') mv"
)


def batch_movements_params(item: str) -> tuple[str, str]:
    """Tham số cho BATCH_MOVEMENTS_OF_ITEM (mặt hàng xuất hiện ở cả hai nhánh UNION ALL)."""
    return (item, item)


# ---- Đọc hiện tại (current read) các dòng giữ chỗ của mặt hàng, sau khi đã khoá Batch ----
#
# MariaDB mặc định REPEATABLE READ: SELECT thường dùng ảnh chụp mở ở lần đọc đầu của giao dịch
# (Frappe thường đã đọc User/Employee/cờ module trước khi vào service), nên có thể không thấy dòng
# giữ chỗ vừa được giao dịch khác commit trong lúc ta chờ khoá Batch -> giữ trùng một tồn.
# `FOR UPDATE` là đọc hiện tại (thấy dữ liệu đã commit mới nhất) và khoá các dòng này theo `name`
# (thứ tự khoá cố định, sau khoá Batch). Tổng theo lô tính ở Python (không GROUP BY + FOR UPDATE).
LOCK_READ_RESERVED_OF_ITEM = (
    "select name, lot_id, warehouse, qty, reserved_for from `tabVita Stock Reservation` "
    "where item = %s and status = 'RESERVED' order by name for update"
)

# Bản đọc thường (không khoá) của cùng câu truy vấn, dùng cho mô phỏng không ghi.
READ_RESERVED_OF_ITEM = LOCK_READ_RESERVED_OF_ITEM.removesuffix(" for update")
