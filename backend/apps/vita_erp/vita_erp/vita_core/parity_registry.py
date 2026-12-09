"""Đăng ký cộng thêm (additive) cho 12 module parity (11 cụm Hynozen/Novamed).

Thuần Python: không import `frappe`, không import `modules.*`. Điểm nối vào
`module_registry`/`hooks`/`router` ở `scripts/wire_parity_modules.md`.
Module tắt = 403 `ERR_MODULE_DISABLED`, không xoá DB.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .errors import CoreModuleLockedError, ModuleDisabledError, UnknownModuleError, VitaError

# 8 hành động quyền của module parity (tập con + manage_config so với rbac.ACTIONS lõi).
PARITY_ACTIONS: tuple[str, ...] = (
    "read", "create", "write", "delete", "submit", "approve", "export", "manage_config",
)  # fmt: skip
PARITY_SCOPES: tuple[str, ...] = (
    "OWN_ONLY", "DEPARTMENT", "APPROVER_QUEUE", "BRANCH_WAREHOUSE", "COMPANY_ALL",
)  # fmt: skip

CATEGORIES: tuple[str, ...] = (
    "Kinh doanh & Kênh bán",
    "Tài chính & Hóa đơn",
    "Vận hành Kho & Thầu",
    "Nhân sự, Cộng tác & AI",
)


@dataclass(frozen=True)
class SubFeature:
    key: str
    display_name: str
    default_enabled: bool = False


@dataclass(frozen=True)
class ParityModule:
    module_key: str
    display_name: str
    category: str
    description: str
    default_enabled: bool = False
    depends_on: tuple[str, ...] = ()
    sub_features: tuple[SubFeature, ...] = ()
    source: str = ""  # nguồn thay thế (hynozen/novamed)
    api_prefix: str = ""
    doctypes: tuple[str, ...] = field(default_factory=tuple)


def _sf(*pairs: tuple[str, str]) -> tuple[SubFeature, ...]:
    return tuple(SubFeature(k, n) for k, n in pairs)


PARITY_MODULES: tuple[ParityModule, ...] = (
    ParityModule(
        "mod_crm",
        "CRM & Khách hàng 360",
        CATEGORIES[0],
        "Pipeline Lead/Deal, hồ sơ khách hàng 360°, chuyển đổi Lead→Deal→Báo giá/Hợp đồng.",
        source="novamed Lead/Deal/KhachHang + hynozen c360",
        api_prefix="vita_crm",
        doctypes=("Vita Lead", "Vita Deal", "Vita Customer Profile"),
        default_enabled=True,
    ),
    ParityModule(
        "mod_omnichannel",
        "Hộp thư đa kênh",
        CATEGORIES[0],
        "Unified Inbox + Channel Adapter Zalo OA, Facebook, Webchat, Tổng đài.",
        sub_features=_sf(
            ("zalo", "Zalo OA"),
            ("facebook", "Facebook Posts/Poll"),
            ("fb_ads", "Facebook Ads"),
            ("webchat", "Webchat"),
            ("telephony", "Tổng đài"),
        ),
        source="hynozen zalo/facebook/ads/webchat/telephony/inbox",
        api_prefix="vita_omni",
        doctypes=("Vita Omni Conversation", "Vita Omni Message", "Vita Channel Account"),
    ),
    ParityModule(
        "mod_portal_miniapp",
        "Cổng KB & Mini App",
        CATEGORIES[0],
        "Cổng tri thức công khai, cổng khách hàng và API Gateway cho Zalo/Web Mini App.",
        sub_features=_sf(("kb_public", "Cổng tri thức công khai"), ("miniapp", "Mini App Gateway")),
        source="hynozen kb_public/miniapp",
        api_prefix="vita_portal",
        doctypes=("Vita KB Article", "Vita Portal Catalog Item", "Vita Portal Order"),
    ),
    ParityModule(
        "mod_treasury",
        "Sổ quỹ & Quỹ tiền kho",
        CATEGORIES[1],
        "Sổ quỹ tiền mặt/ngân hàng, quỹ tiền kho, import sao kê, webhook PayOS.",
        depends_on=("mod_accounting",),
        sub_features=_sf(("payos", "Cổng PayOS"), ("cash_import", "Import sao kê/sổ quỹ")),
        source="hynozen payos/cash/cashbook/cash_import + novamed KhoTien",
        api_prefix="vita_treasury",
        doctypes=("Vita Cashbook", "Vita Cash Entry", "Vita Warehouse Cash Shift"),
        default_enabled=True,
    ),
    ParityModule(
        "mod_einvoice",
        "Hóa đơn điện tử",
        CATEGORIES[1],
        "Phát hành/điều chỉnh/thay thế/hủy/tra cứu HĐĐT qua Provider Adapter.",
        depends_on=("mod_accounting",),
        source="hynozen einvoice",
        api_prefix="vita_einvoice",
        doctypes=("Vita E-Invoice", "Vita E-Invoice Log"),
    ),
    ParityModule(
        "mod_accounting_reports",
        "Báo cáo kế toán mở rộng",
        CATEGORIES[1],
        "Công nợ, doanh thu - chi phí, dòng tiền, sổ quỹ, export Excel.",
        depends_on=("mod_accounting",),
        source="hynozen acc_reports",
        api_prefix="vita_accrep",
        default_enabled=True,
    ),
    ParityModule(
        "mod_inventory_ops",
        "Quy trình kho chi tiết",
        CATEGORIES[2],
        "Nhập, xuất, điều chuyển, soạn gộp, kiểm kê, việc kho.",
        depends_on=("mod_inventory",),
        source="novamed quy trình kho",
        api_prefix="vita_invops",
        doctypes=(
            "Vita Goods Receipt",
            "Vita Goods Issue",
            "Vita Stock Transfer",
            "Vita Pick Wave",
            "Vita Stock Count",
            "Vita Warehouse Task",
        ),
        default_enabled=True,
    ),
    ParityModule(
        "mod_tender_kanban",
        "Kanban gói thầu",
        CATEGORIES[2],
        "Bảng Kanban điều phối gói thầu/hợp đồng thầu qua Ports của mod_tender_moq.",
        depends_on=("mod_tender_moq",),
        source="novamed ThauKanban",
        api_prefix="vita_tkanban",
        default_enabled=True,
    ),
    ParityModule(
        "mod_hrm_comp",
        "Bảng công, Chính sách & Lương thưởng",
        CATEGORIES[3],
        "Bảng công tháng, chính sách nội bộ có phiên bản/xác nhận đọc, động cơ lương thưởng.",
        depends_on=("mod_hrm",),
        source="novamed BangCong + hynozen compensation/comp_rules/policy",
        api_prefix="vita_hrmcomp",
        doctypes=("Vita Timesheet Month", "Vita Policy", "Vita Comp Rule", "Vita Comp Run"),
        default_enabled=True,
    ),
    ParityModule(
        "mod_projects",
        "Dự án & Bảng việc",
        CATEGORIES[3],
        "Dự án, bảng việc Kanban/List/Calendar, checklist, liên kết CRM/HĐ/Thầu.",
        source="novamed DuAn/BangViec",
        api_prefix="vita_projects",
        doctypes=("Vita Project", "Vita Work Item", "Vita Project Risk"),
        default_enabled=True,
    ),
    ParityModule(
        "mod_collab",
        "Chat, Cuộc họp & Lịch",
        CATEGORIES[3],
        "Chat nội bộ, cuộc họp (agenda/biên bản/action items), lịch dùng chung.",
        source="novamed Chat/Hop/Lich",
        api_prefix="vita_collab",
        doctypes=("Vita Chat Channel", "Vita Chat Message", "Vita Meeting", "Vita Calendar Event"),
        default_enabled=True,
    ),
    ParityModule(
        "mod_ai_copilot",
        "Trợ lý AI / Copilot",
        CATEGORIES[3],
        "Cổng AI/Copilot dùng chung: kill-switch, ngân sách, che PII trước khi gọi LLM.",
        source="hynozen ai/copilot",
        api_prefix="vita_ai",
        doctypes=("Vita AI Usage Log",),
    ),
)

PARITY_KEYS: tuple[str, ...] = tuple(m.module_key for m in PARITY_MODULES)
_BY_KEY: Mapping[str, ParityModule] = {m.module_key: m for m in PARITY_MODULES}
# Phụ thuộc CỨNG tới module lõi (mod_accounting, mod_inventory, mod_hrm, mod_tender_moq).
PARITY_HARD_DEPS: Mapping[str, frozenset[str]] = {
    m.module_key: frozenset(m.depends_on) for m in PARITY_MODULES if m.depends_on
}


def get_module(key: str) -> ParityModule:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise UnknownModuleError(f"unknown parity module {key}") from None


def effective_state(
    requested: Mapping[str, bool], core_effective: Mapping[str, bool]
) -> dict[str, bool]:
    """Bật hiệu lực = được yêu cầu bật VÀ mọi phụ thuộc cứng bật hiệu lực (lõi hoặc parity)."""
    state: dict[str, bool] = {}

    def on(key: str) -> bool:
        if key in state:
            return state[key]
        if key in core_effective:
            return bool(core_effective[key])
        return False

    for m in PARITY_MODULES:  # deps parity (nếu có) khai báo trước module phụ thuộc
        state[m.module_key] = bool(requested.get(m.module_key, m.default_enabled)) and all(
            on(d) for d in m.depends_on
        )
    return state


def validate_toggle(
    requested: Mapping[str, bool],
    core_effective: Mapping[str, bool],
    module: str,
    enable: bool,
) -> None:
    """Bật: mọi dependency phải đang bật. Tắt: không còn module phụ thuộc đang bật."""
    get_module(module)
    eff = effective_state(requested, core_effective)

    def is_on(key: str) -> bool:
        return eff[key] if key in eff else bool(core_effective.get(key, False))

    if enable:
        missing = sorted(d for d in _BY_KEY[module].depends_on if not is_on(d))
        if missing:
            raise VitaError(f"enable {', '.join(missing)} first")
    else:
        dependents = sorted(m for m, ds in PARITY_HARD_DEPS.items() if module in ds and eff[m])
        if dependents:
            raise VitaError(f"disable {', '.join(dependents)} first")


def cascade_disable(requested: Mapping[str, bool], module: str) -> dict[str, bool]:
    """Tắt `module` và mọi module parity phụ thuộc bắc cầu (xác nhận cascade)."""
    get_module(module)
    out = dict(requested)
    out[module] = False
    changed = True
    while changed:
        changed = False
        for m, ds in PARITY_HARD_DEPS.items():
            if out.get(m) and any(not out.get(d, True) for d in ds if d in _BY_KEY):
                out[m] = False
                changed = True
    return out


def require_enabled(
    requested: Mapping[str, bool], core_effective: Mapping[str, bool], module: str
) -> None:
    if module == "mod_core":
        raise CoreModuleLockedError("mod_core is always on")
    if not effective_state(requested, core_effective).get(module, False):
        raise ModuleDisabledError(f"{module} is disabled")


def permission_rows() -> tuple[tuple[str, str, str], ...]:
    """Hàng quyền cần sinh cho `Vita Position Role Matrix`: (module, action, scope)."""
    return tuple((m, a, s) for m in PARITY_KEYS for a in PARITY_ACTIONS for s in PARITY_SCOPES)


def default_settings() -> dict[str, dict[str, object]]:
    """Cấu hình mặc định cho `Vita Module Config`: tắt hết, sub-feature tắt hết."""
    return {
        m.module_key: {
            "enabled": m.default_enabled,
            "sub_features": {s.key: s.default_enabled for s in m.sub_features},
        }
        for m in PARITY_MODULES
    }
