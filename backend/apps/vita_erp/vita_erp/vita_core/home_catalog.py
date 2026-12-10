"""Danh mục khối thẻ "Hôm nay" và nút chính theo persona (thuần, không import frappe).

Persona KHÔNG đọc từ tên chức danh: suy từ quyền thật của người dùng (ma trận Vị trí), nên vị trí
nào được cấp quyền duyệt thì tự có persona `approver`. Một khối chỉ hiện khi vai có quyền `action`
của khối (mặc định `read`) trên module nguồn; từng bản ghi còn qua Data Scope ở tầng service.

27 khối, mỗi khối là một `BlockSpec`: DocType nguồn + hàm `match` thuần (không I/O) để kiểm thử.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

Row = dict[str, Any]
Can = Callable[[str, str], bool]

STALLED_DAYS = 14  # Deal đứng yên: không đổi bước quá N ngày
UNANSWERED_HOURS = 4  # Lead mở chưa có phản hồi quá N giờ
CLOSING_DAYS = 7
EXPIRING_DAYS = 30
SHELF_DAYS = 60
ITEMS_SHOWN = 5

PERSONAS = ("approver", "sales", "warehouse", "finance", "hr", "tender", "worker")


@dataclass(frozen=True)
class Ctx:
    today: date
    me: str
    now_iso: str = ""  # `YYYY-MM-DD HH:MM:SS` cho khối tính theo giờ


def d10(v: Any) -> str:
    return "" if v in (None, "") else str(v)[:10]


def _before(v: Any, day: date) -> bool:
    s = d10(v)
    return bool(s) and s < day.isoformat()


def _within(v: Any, day: date, days: int) -> bool:
    s = d10(v)
    return bool(s) and s <= (day + timedelta(days=days)).isoformat()


def _open_deal(r: Row) -> bool:
    return r.get("status") == "Open" and not r.get("is_deleted")


def stalled_days(row: Row, today: date) -> int:
    s = d10(row.get("stage_since"))
    if not s:
        return 0
    try:
        return max(0, (today - date.fromisoformat(s)).days)
    except ValueError:
        return 0


def hours_since(row: Row, now_iso: str) -> float:
    """Số giờ từ mốc bắt đầu chờ (`waiting_since`, rồi `creation`) tới `now_iso`; 0 khi thiếu dữ liệu."""
    try:
        a = _parse(str(row.get("waiting_since") or row.get("creation") or ""))
        b = _parse(now_iso)
    except ValueError:
        return 0.0
    return max(0.0, (b - a).total_seconds() / 3600)


def _parse(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("T", " ")[:19])


def dec(v: Any) -> Decimal:
    return Decimal(str(v if v not in (None, "") else 0))


@dataclass(frozen=True)
class BlockSpec:
    id: str
    title: str
    module: str
    doctype: str
    fields: tuple[str, ...]
    route: str  # trang danh sách
    match: Callable[[Row, Ctx], bool]
    label: Callable[[Row], str]
    sub: Callable[[Row], str]
    item_route: str = ""  # có `{name}`; rỗng -> dùng `route`
    action: str = "read"
    personas: tuple[str, ...] = ()
    alert: Callable[[Row, Ctx], bool] | None = None
    icon: str = "tasks"
    sort: Callable[[Row], str] | None = None
    scoped: bool = (
        True  # False: DocType ngoài (Batch) không có owner/phòng ban -> chỉ kiểm quyền module
    )
    count_amount: str = ""  # trường tiền cộng dồn (Decimal ở service)


def _f(*names: str) -> tuple[str, ...]:
    return ("name", "owner", "department", "branch", *names)


def _col(name: str) -> Callable[[Row], str]:
    return lambda r: str(r.get(name) or "")


def _dcol(name: str) -> Callable[[Row], str]:
    return lambda r: d10(r.get(name))


BLOCKS: tuple[BlockSpec, ...] = (
    # --- duyệt
    BlockSpec(
        "approvals_pending",
        "Phiếu chờ tôi duyệt",
        "mod_approvals",
        "Vita Approval Request",
        _f("ref_doctype", "ref_name", "status", "sla_deadline", "pending_approvers", "requester"),
        "/vita/approvals",
        lambda r, c: (
            r.get("status") in ("PENDING", "PENDING_CEO_T5")
            and f",{c.me}," in str(r.get("pending_approvers") or "")
        ),
        lambda r: (
            f"{r.get('ref_doctype') or ''} {r.get('ref_name') or ''}".strip() or str(r["name"])
        ),
        lambda r: (
            "Hạn SLA " + d10(r.get("sla_deadline")) if r.get("sla_deadline") else "Chưa đặt SLA"
        ),
        "/vita/approvals/{name}",
        "approve",
        ("approver",),
        lambda r, c: _before(r.get("sla_deadline"), c.today),
        "clipboardCheck",
        _dcol("sla_deadline"),
    ),
    BlockSpec(
        "approvals_mine",
        "Phiếu tôi đã gửi, chưa duyệt xong",
        "mod_approvals",
        "Vita Approval Request",
        _f("ref_doctype", "ref_name", "status", "sla_deadline", "requester"),
        "/vita/approvals",
        lambda r, c: (
            r.get("status") in ("PENDING", "PENDING_CEO_T5") and r.get("requester") == c.me
        ),
        lambda r: (
            f"{r.get('ref_doctype') or ''} {r.get('ref_name') or ''}".strip() or str(r["name"])
        ),
        lambda r: "Chờ CEO (T5)" if r.get("status") == "PENDING_CEO_T5" else "Đang chờ duyệt",
        "/vita/approvals/{name}",
        "read",
        ("worker", "sales"),
        lambda r, c: _before(r.get("sla_deadline"), c.today),
        "send",
    ),
    # --- bán hàng / CRM
    BlockSpec(
        "deals_hot",
        "Deal sắp chốt",
        "mod_crm",
        "Vita Deal",
        _f("title", "stage", "probability", "amount", "status", "is_deleted"),
        "/vita/crm",
        lambda r, c: _open_deal(r) and int(r.get("probability") or 0) >= 60,
        _col("title"),
        _col("stage"),
        "/vita/crm/deals/{name}",
        "read",
        ("sales",),
        icon="trend",
        sort=lambda r: f"{999 - int(r.get('probability') or 0):03d}",
        count_amount="amount",
    ),
    BlockSpec(
        "deals_stalled",
        "Deal đứng yên",
        "mod_crm",
        "Vita Deal",
        _f("title", "stage", "stage_since", "status", "is_deleted"),
        "/vita/crm/funnel?xem=dung_yen",
        lambda r, c: _open_deal(r) and stalled_days(r, c.today) > STALLED_DAYS,
        _col("title"),
        lambda r: f"{r.get('stage') or ''}",
        "/vita/crm/deals/{name}",
        "read",
        ("sales",),
        lambda r, c: stalled_days(r, c.today) > 2 * STALLED_DAYS,
        "hourglass",
        _dcol("stage_since"),
    ),
    BlockSpec(
        "leads_open",
        "Lead đang mở",
        "mod_crm",
        "Vita Lead",
        _f("lead_name", "status", "is_deleted"),
        "/vita/crm/leads",
        lambda r, c: r.get("status") == "Open" and not r.get("is_deleted"),
        _col("lead_name"),
        lambda r: "",
        "/vita/crm/leads/{name}",
        "read",
        ("sales",),
        icon="userPlus",
    ),
    BlockSpec(
        "leads_unanswered",
        "Lead chưa phản hồi",
        "mod_crm",
        "Vita Lead",
        _f("lead_name", "status", "lead_owner", "waiting_since", "creation", "is_deleted"),
        "/vita/crm/leads",
        lambda r, c: (
            r.get("status") == "Open"
            and not r.get("is_deleted")
            and hours_since(r, c.now_iso) >= UNANSWERED_HOURS
        ),
        _col("lead_name"),
        lambda r: f"Phụ trách: {r.get('lead_owner') or 'chưa gán'}",
        "/vita/crm/leads/{name}",
        "read",
        ("sales",),
        lambda r, c: True,
        "alert",
    ),
    BlockSpec(
        "sales_pending",
        "Báo giá chờ duyệt",
        "mod_sales",
        "Vita Sales Quotation",
        _f("customer", "status", "total"),
        "/vita/sales",
        lambda r, c: r.get("status") == "Pending Approval",
        _col("customer"),
        lambda r: "Chờ duyệt",
        "/vita/sales/{name}",
        "read",
        ("sales", "approver"),
        icon="receipt",
        count_amount="total",
    ),
    BlockSpec(
        "contracts_expiring",
        "Hợp đồng sắp hết hạn",
        "mod_contracts",
        "Vita Contract",
        _f("title", "end_date", "status"),
        "/vita/contracts",
        lambda r, c: (
            r.get("status") == "Active" and _within(r.get("end_date"), c.today, EXPIRING_DAYS)
        ),
        _col("title"),
        _dcol("end_date"),
        "/vita/contracts/{name}",
        "read",
        ("sales", "tender", "finance"),
        lambda r, c: _before(r.get("end_date"), c.today),
        "contract",
        _dcol("end_date"),
    ),
    # --- thầu
    BlockSpec(
        "tenders_closing",
        "Gói thầu sắp đóng",
        "mod_tender_kanban",
        "Vita Tender Package",
        _f("tender_name", "status", "bid_close"),
        "/vita/tender/kanban",
        lambda r, c: (
            r.get("status") in ("Theo dõi kế hoạch", "Mời thầu", "Chuẩn bị hồ sơ")
            and _within(r.get("bid_close"), c.today, CLOSING_DAYS)
            and not _before(r.get("bid_close"), c.today)
        ),
        _col("tender_name"),
        lambda r: "Đóng thầu " + d10(r.get("bid_close")),
        "/vita/tender/kanban/{name}",
        "read",
        ("tender",),
        lambda r, c: _within(r.get("bid_close"), c.today, 2),
        "gavel",
        _dcol("bid_close"),
    ),
    BlockSpec(
        "tender_deliveries_due",
        "Giao hàng thầu đến hạn",
        "mod_tender_moq",
        "Vita Tender Delivery",
        _f("tender", "due_date", "amount", "paid_amount"),
        "/vita/tender/call-offs",
        lambda r, c: (
            _within(r.get("due_date"), c.today, CLOSING_DAYS)
            and dec(r.get("paid_amount")) < dec(r.get("amount"))
        ),
        lambda r: f"Thầu {r.get('tender') or r['name']}",
        lambda r: "Hạn thu " + d10(r.get("due_date")),
        "",
        "read",
        ("tender", "finance"),
        lambda r, c: _before(r.get("due_date"), c.today),
        "truck",
        _dcol("due_date"),
    ),
    # --- việc
    BlockSpec(
        "work_mine",
        "Việc của tôi",
        "mod_projects",
        "Vita Work Item",
        _f("title", "status", "due_date", "assignee"),
        "/vita/projects/my",
        lambda r, c: (
            r.get("assignee") == c.me
            and r.get("status") not in ("Completed", "Cancelled", "Done", "Hoàn thành")
        ),
        _col("title"),
        _dcol("due_date"),
        "",
        "read",
        ("worker",),
        lambda r, c: _before(r.get("due_date"), c.today),
        "tasks",
        _dcol("due_date"),
    ),
    BlockSpec(
        "work_overdue",
        "Việc quá hạn toàn công ty",
        "mod_projects",
        "Vita Work Item",
        _f("title", "status", "due_date", "assignee"),
        "/vita/projects/list",
        lambda r, c: (
            r.get("status") not in ("Completed", "Cancelled", "Done", "Hoàn thành")
            and _before(r.get("due_date"), c.today)
        ),
        _col("title"),
        lambda r: f"{d10(r.get('due_date'))} · {r.get('assignee') or 'chưa giao'}",
        "",
        "read",
        ("approver", "worker"),
        lambda r, c: True,
        "alert",
        _dcol("due_date"),
    ),
    BlockSpec(
        "work_review",
        "Việc chờ tôi nghiệm thu",
        "mod_projects",
        "Vita Work Item",
        _f("title", "status", "assigned_by", "assignee"),
        "/vita/projects/my",
        lambda r, c: r.get("status") == "Pending Review" and r.get("assigned_by") == c.me,
        _col("title"),
        lambda r: f"Người làm: {r.get('assignee') or ''}",
        "",
        "read",
        ("worker",),
        icon="fileCheck",
    ),
    # --- nhân sự
    BlockSpec(
        "leave_pending",
        "Đơn nghỉ chờ duyệt",
        "mod_hrm",
        "Vita Leave Request",
        _f("employee", "leave_type", "from_date", "to_date", "status"),
        "/vita/hrm/requests",
        lambda r, c: r.get("status") == "Pending Approval",
        lambda r: f"{r.get('employee') or ''} · {r.get('leave_type') or ''}",
        lambda r: f"{d10(r.get('from_date'))} đến {d10(r.get('to_date'))}",
        "/vita/hrm/leave-requests/{name}",
        "approve",
        ("hr", "approver"),
        icon="calendarClock",
        sort=_dcol("from_date"),
    ),
    # --- mua hàng
    BlockSpec(
        "purchase_pending",
        "Yêu cầu mua chờ duyệt",
        "mod_purchase",
        "Vita Purchase Request",
        _f("title", "supplier", "total", "status"),
        "/vita/purchase",
        lambda r, c: r.get("status") == "Pending Approval",
        _col("title"),
        _col("supplier"),
        "/vita/purchase/{name}",
        "read",
        ("approver", "finance"),
        icon="purchase",
        count_amount="total",
    ),
    # --- bán lẻ
    BlockSpec(
        "retail_orders_open",
        "Đơn lẻ cần xử lý",
        "mod_retail",
        "Vita Retail Order",
        _f("customer", "stage", "total", "payment_mode"),
        "/vita/retail/orders",
        lambda r, c: r.get("stage") in ("NEW", "CONFIRMED", "PACKING"),
        _col("customer"),
        lambda r: {"NEW": "Mới", "CONFIRMED": "Đã xác nhận", "PACKING": "Đang đóng gói"}.get(
            str(r.get("stage")), ""
        ),
        "",
        "read",
        ("sales", "warehouse"),
        icon="cart",
        count_amount="total",
    ),
    BlockSpec(
        "retail_orders_shipping",
        "Đơn lẻ đang giao",
        "mod_retail",
        "Vita Retail Order",
        _f("customer", "stage", "total", "payment_mode"),
        "/vita/retail/orders",
        lambda r, c: r.get("stage") == "SHIPPING",
        _col("customer"),
        lambda r: (
            "Thu hộ (COD)" if r.get("payment_mode") == "COD" else str(r.get("payment_mode") or "")
        ),
        "",
        "read",
        ("warehouse", "sales"),
        icon="truck",
        count_amount="total",
    ),
    BlockSpec(
        "retail_debt",
        "Công nợ đơn lẻ",
        "mod_retail",
        "Vita Retail Order",
        _f("customer", "stage", "debt_amount"),
        "/vita/retail/orders",
        lambda r, c: (
            dec(r.get("debt_amount")) > 0 and r.get("stage") not in ("CANCELLED", "RETURNED")
        ),
        _col("customer"),
        lambda r: "Còn nợ",
        "",
        "read",
        ("finance",),
        icon="coins",
        count_amount="debt_amount",
    ),
    # --- kho
    BlockSpec(
        "inventory_jobs_open",
        "Kho cần giao",
        "mod_inventory_ops",
        "Vita Inventory Op",
        _f("op_type", "status"),
        "/vita/inventory-ops/jobs",
        lambda r, c: (
            r.get("op_type") == "JOB"
            and r.get("status") in ("Cần soạn", "Đã soạn", "Chờ gửi", "Đang giao")
        ),
        lambda r: f"Phiếu giao {r['name']}",
        _col("status"),
        "/vita/inventory-ops/jobs/{name}",
        "read",
        ("warehouse",),
        lambda r, c: r.get("status") == "Cần soạn",
        "outbound",
    ),
    BlockSpec(
        "inventory_inbound",
        "Hàng về",
        "mod_inventory_ops",
        "Vita Inventory Op",
        _f("op_type", "status"),
        "/vita/inventory-ops/transfer",
        lambda r, c: r.get("op_type") == "TRANSFER" and r.get("status") == "IN_TRANSIT",
        lambda r: f"Phiếu chuyển {r['name']}",
        lambda r: "Đang vận chuyển",
        "",
        "read",
        ("warehouse",),
        icon="inbound",
    ),
    BlockSpec(
        "lots_near_expiry",
        "Lô cận hạn",
        "mod_inventory",
        "Batch",
        ("name", "batch_id", "item", "expiry_date", "disabled", "owner"),
        "/vita/inventory/batches",
        lambda r, c: (
            not r.get("disabled")
            and bool(d10(r.get("expiry_date")))
            and _within(r.get("expiry_date"), c.today, SHELF_DAYS)
        ),
        lambda r: f"{r.get('batch_id') or r['name']}",
        lambda r: f"{r.get('item') or ''} · hạn {d10(r.get('expiry_date'))}",
        "",
        "read",
        ("warehouse", "approver"),
        lambda r, c: _before(r.get("expiry_date"), c.today),
        "flask",
        _dcol("expiry_date"),
        scoped=False,
    ),
    # --- tiền
    BlockSpec(
        "handover_pending",
        "Tiền đang giữ chờ bàn giao",
        "mod_treasury",
        "Vita Cash Handover",
        _f("warehouse", "keeper", "net_amount", "status"),
        "/vita/treasury/handover",
        lambda r, c: r.get("status") == "PENDING",
        lambda r: f"Kho {r.get('warehouse') or ''}",
        lambda r: f"Thủ kho {r.get('keeper') or ''}",
        "",
        "read",
        ("finance", "warehouse"),
        icon="handCoins",
        count_amount="net_amount",
    ),
    BlockSpec(
        "voucher_pending",
        "Phiếu chi chờ duyệt",
        "mod_treasury",
        "Vita Payment Voucher",
        _f("payee", "purpose", "amount", "status"),
        "/vita/treasury/vouchers",
        lambda r, c: r.get("status") == "PENDING_APPROVAL",
        _col("payee"),
        _col("purpose"),
        "",
        "read",
        ("finance", "approver"),
        icon="banknote",
        count_amount="amount",
    ),
    BlockSpec(
        "cash_shift_variance",
        "Ca thu chi lệch quỹ",
        "mod_treasury",
        "Vita Warehouse Cash Shift",
        _f("warehouse", "keeper", "variance", "status"),
        "/vita/treasury/shift",
        lambda r, c: r.get("status") == "PENDING_VARIANCE",
        lambda r: f"Kho {r.get('warehouse') or ''}",
        lambda r: f"Lệch {r.get('variance') or 0}",
        "",
        "read",
        ("finance",),
        lambda r, c: True,
        "scale",
    ),
    BlockSpec(
        "payout_pending",
        "Lô chi hoa hồng chưa chi",
        "mod_retail",
        "Vita Payout Batch",
        _f("batch_type", "period_to", "total_net", "status"),
        "/vita/retail/payouts",
        lambda r, c: r.get("status") in ("DRAFT", "APPROVED"),
        lambda r: f"Lô {r.get('batch_type') or ''} đến {d10(r.get('period_to'))}",
        lambda r: "Đã duyệt, chờ chi" if r.get("status") == "APPROVED" else "Bản nháp",
        "",
        "read",
        ("finance",),
        icon="coins",
        count_amount="total_net",
    ),
    BlockSpec(
        "einvoice_errors",
        "Hóa đơn điện tử lỗi",
        "mod_einvoice",
        "Vita E-Invoice",
        _f("customer_name", "last_error", "status"),
        "/vita/einvoice",
        lambda r, c: r.get("status") == "ERROR",
        _col("customer_name"),
        _col("last_error"),
        "",
        "read",
        ("finance",),
        lambda r, c: True,
        "alert",
    ),
    # --- lịch
    BlockSpec(
        "meetings_today",
        "Cuộc họp hôm nay",
        "mod_collab",
        "Vita Meeting",
        _f("title", "starts_at", "room", "status"),
        "/vita/meetings",
        lambda r, c: (
            r.get("status") != "CANCELLED" and d10(r.get("starts_at")) == c.today.isoformat()
        ),
        _col("title"),
        lambda r: (
            str(r.get("starts_at") or "")[11:16] + (f" · {r['room']}" if r.get("room") else "")
        ),
        "",
        "read",
        ("worker", "approver", "sales", "tender", "hr", "finance", "warehouse"),
        icon="calendarCheck",
        sort=lambda r: str(r.get("starts_at") or ""),
    ),
)
assert len(BLOCKS) == 27 and len({b.id for b in BLOCKS}) == 27


# ---------------------------------------------------------------- persona và nút chính
def infer_personas(can: Can) -> tuple[str, ...]:
    """Persona suy từ quyền thật (không từ tên vị trí). Luôn có `worker` khi đọc được module Việc."""
    out: list[str] = []
    if can("mod_approvals", "approve"):
        out.append("approver")
    if can("mod_crm", "create"):
        out.append("sales")
    if can("mod_inventory_ops", "write") or can("mod_inventory_ops", "create"):
        out.append("warehouse")
    if can("mod_treasury", "approve") or can("mod_treasury", "write"):
        out.append("finance")
    if can("mod_hrm", "approve"):
        out.append("hr")
    if can("mod_tender_kanban", "write") or can("mod_tender_moq", "write"):
        out.append("tender")
    if can("mod_projects", "read"):
        out.append("worker")
    return tuple(out)


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label: str
    route: str
    module: str
    action: str
    icon: str
    personas: tuple[str, ...]


ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec(
        "approve",
        "Duyệt phiếu",
        "/vita/approvals",
        "mod_approvals",
        "approve",
        "approve",
        ("approver",),
    ),
    ActionSpec(
        "assign_task",
        "Giao việc",
        "/vita/projects/new",
        "mod_projects",
        "create",
        "tasks",
        ("approver", "worker", "hr", "tender"),
    ),
    ActionSpec(
        "new_deal", "Tạo deal", "/vita/crm?new=1", "mod_crm", "create", "handshake", ("sales",)
    ),
    ActionSpec(
        "new_lead",
        "Thêm lead",
        "/vita/crm/leads?new=1",
        "mod_crm",
        "create",
        "userPlus",
        ("sales",),
    ),
    ActionSpec(
        "issue_stock",
        "Xuất hàng",
        "/vita/inventory-ops/issue",
        "mod_inventory_ops",
        "write",
        "outbound",
        ("warehouse",),
    ),
    ActionSpec(
        "receive_stock",
        "Nhận hàng",
        "/vita/inventory-ops/receipt",
        "mod_inventory_ops",
        "write",
        "inbound",
        ("warehouse",),
    ),
    ActionSpec(
        "voucher",
        "Lập phiếu chi",
        "/vita/treasury/vouchers",
        "mod_treasury",
        "create",
        "banknote",
        ("finance",),
    ),
    ActionSpec(
        "tender",
        "Mở gói thầu",
        "/vita/tender/kanban",
        "mod_tender_kanban",
        "read",
        "gavel",
        ("tender",),
    ),
    ActionSpec(
        "leave",
        "Xin nghỉ phép",
        "/vita/hrm/requests?new=1",
        "mod_hrm",
        "create",
        "calendarClock",
        ("hr", "worker"),
    ),
    ActionSpec("punch", "Chấm công", "/vita/hrm/my-day", "mod_hrm", "read", "clock", ()),
)
PRIMARY_MAX = 3


def pick_actions(personas: Iterable[str], can: Can) -> list[ActionSpec]:
    """Tối đa 3 nút: ưu tiên nút khớp persona (theo thứ tự persona), rồi nút chung; chỉ nút vai được phép."""
    ps = list(personas)
    allowed = [a for a in ACTIONS if can(a.module, a.action)]

    def rank(a: ActionSpec) -> tuple[int, int]:
        hit = [ps.index(p) for p in a.personas if p in ps]
        return (min(hit) if hit else len(ps) + 1, ACTIONS.index(a))

    return sorted(allowed, key=rank)[:PRIMARY_MAX]


def block_rank(spec: BlockSpec, personas: Iterable[str]) -> tuple[int, int]:
    ps = list(personas)
    hit = [ps.index(p) for p in spec.personas if p in ps]
    return (min(hit) if hit else len(ps) + 1, BLOCKS.index(spec))


def evaluate(spec: BlockSpec, rows: Iterable[Row], ctx: Ctx) -> tuple[list[Row], int]:
    """(các dòng khớp đã sắp xếp, số dòng cảnh báo). Hàm thuần."""
    hit = [r for r in rows if spec.match(r, ctx)]
    if spec.sort:
        hit.sort(key=spec.sort)
    alerts = sum(1 for r in hit if spec.alert and spec.alert(r, ctx))
    return hit, alerts


def item_of(spec: BlockSpec, row: Row) -> dict[str, str]:
    route = spec.item_route.replace("{name}", str(row["name"])) if spec.item_route else spec.route
    return {"label": spec.label(row), "sub": spec.sub(row), "route": route}
