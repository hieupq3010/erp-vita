import { can, isModuleEnabled, type Bootstrap, type ModuleId } from './access'

/** Một thẻ KPI của Control Tower. Chỉ hiện khi module bật và vị trí có quyền đọc (FE chỉ phản chiếu, server vẫn kiểm). */
interface KpiDef {
  readonly id: string
  readonly module: ModuleId
  readonly label: string
  readonly route: string
  /** Đếm bản ghi DocType khớp bộ lọc; không có thì lấy số dòng hàng đợi duyệt. */
  readonly doctype?: string
  readonly filters?: Readonly<Record<string, string>>
}

export const KPI_DEFS: readonly KpiDef[] = [
  { id: 'approvals', module: 'mod_approvals', label: 'Phiếu chờ tôi duyệt', route: '/vita/approvals' },
  { id: 'purchase', module: 'mod_purchase', label: 'Yêu cầu mua hàng chờ duyệt', route: '/vita/purchase', doctype: 'Vita Purchase Request', filters: { status: 'Pending Approval' } },
  { id: 'sales', module: 'mod_sales', label: 'Báo giá chờ duyệt', route: '/vita/sales', doctype: 'Vita Sales Quotation', filters: { status: 'Pending Approval' } },
  { id: 'contracts', module: 'mod_contracts', label: 'Hợp đồng đang hiệu lực', route: '/vita/contracts', doctype: 'Vita Contract', filters: { status: 'Active' } },
  { id: 'inventory', module: 'mod_inventory', label: 'Giữ chỗ tồn đang hiệu lực', route: '/vita/inventory', doctype: 'Vita Stock Reservation', filters: { status: 'RESERVED' } },
  { id: 'accounting', module: 'mod_accounting', label: 'Hoá đơn nháp', route: '/vita/accounting', doctype: 'Vita Invoice Draft' },
  { id: 'retail', module: 'mod_retail', label: 'Khuyến mại đang bật', route: '/vita/retail/promotions', doctype: 'Vita Promotion', filters: { enabled: '1' } },
  { id: 'hrm', module: 'mod_hrm', label: 'Đơn nghỉ chờ duyệt', route: '/vita/hrm/leave', doctype: 'Vita Leave Request', filters: { status: 'Pending Approval' } },
  { id: 'tender', module: 'mod_tender_moq', label: 'Đơn gọi hàng đang mở', route: '/vita/tender/call-offs', doctype: 'Vita Tender Call Off', filters: { status: 'Open' } },
]

/** Số dòng tối đa REST trả về một lần (limit_page_length của listDocs): từ mức này hiển thị "N+". */
export const KPI_CAP = 200

interface KpiCard {
  readonly id: string
  readonly label: string
  readonly route: string
  readonly value: string
}

export function kpiText(count: number | null | undefined): string {
  if (count === null || count === undefined) return '—'
  return count >= KPI_CAP ? `${KPI_CAP}+` : String(count)
}

/** Thẻ KPI cho module bật và có quyền đọc; `counts` theo id thẻ (thiếu = chưa tải). */
export function buildKpiCards(defs: readonly KpiDef[], b: Bootstrap, counts: Readonly<Record<string, number | null>>): KpiCard[] {
  return defs
    .filter((d) => isModuleEnabled(b, d.module) && can(b, d.module, 'read'))
    .map((d) => ({ id: d.id, label: d.label, route: d.route, value: kpiText(counts[d.id]) }))
}
