"""34 đơn vị hành chính cấp tỉnh sau sáp nhập (Nghị quyết 202/2025/QH15, hiệu lực 12/6/2025). Hàm thuần, không I/O.

Nguồn đối chiếu: `E:\\erp-novamed\\apps\\nvm_web\\nvm_web\\tinh_thanh.py`. Dữ liệu cũ trên khách/lead đã có không bị ảnh hưởng:
chỉ khách MỚI tạo qua form deal phải chọn trong danh sách.
"""

from __future__ import annotations

import re
import unicodedata

from vita_erp.vita_core.errors import InvalidArgumentError

CITIES: tuple[str, ...] = ("Hà Nội", "Huế", "Hải Phòng", "Đà Nẵng", "TP. Hồ Chí Minh", "Cần Thơ")
PROVINCES: tuple[str, ...] = (
    "Tuyên Quang", "Lào Cai", "Thái Nguyên", "Phú Thọ", "Bắc Ninh", "Hưng Yên", "Ninh Bình",
    "Quảng Trị", "Quảng Ngãi", "Gia Lai", "Khánh Hòa", "Lâm Đồng", "Đắk Lắk", "Đồng Nai",
    "Tây Ninh", "Vĩnh Long", "Đồng Tháp", "Cà Mau", "An Giang", "Lai Châu", "Điện Biên",
    "Sơn La", "Lạng Sơn", "Quảng Ninh", "Thanh Hóa", "Nghệ An", "Hà Tĩnh", "Cao Bằng",
)  # fmt: skip
ALL: tuple[str, ...] = CITIES + PROVINCES

_ALIASES = {
    "ho chi minh": "TP. Hồ Chí Minh", "thanh pho ho chi minh": "TP. Hồ Chí Minh",
    "tphcm": "TP. Hồ Chí Minh", "tp hcm": "TP. Hồ Chí Minh", "hcm": "TP. Hồ Chí Minh",
    "tp ho chi minh": "TP. Hồ Chí Minh", "sai gon": "TP. Hồ Chí Minh",
    "thanh pho ha noi": "Hà Nội", "tp ha noi": "Hà Nội",
    "thanh pho hue": "Huế", "tp hue": "Huế",
    "thanh pho hai phong": "Hải Phòng", "tp hai phong": "Hải Phòng",
    "thanh pho da nang": "Đà Nẵng", "tp da nang": "Đà Nẵng",
    "thanh pho can tho": "Cần Thơ", "tp can tho": "Cần Thơ",
}  # fmt: skip


def _fold(s: str) -> str:
    t = unicodedata.normalize("NFKD", s).replace("đ", "d").replace("Đ", "D")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


_BY_KEY = {_fold(p): p for p in ALL}
_BY_KEY.update(_ALIASES)


def canonical(text: str) -> str:
    """Tên tỉnh gõ vào -> tên chuẩn; rỗng -> ''; ngoài danh sách 34 -> InvalidArgumentError."""
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    hit = _BY_KEY.get(_fold(s))
    if hit is None:
        raise InvalidArgumentError("Tỉnh / thành phải chọn trong danh sách 34 tỉnh, thành phố")
    return hit
