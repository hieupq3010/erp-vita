/** Logic hiển thị thuần cho 5 màn Thầu/MOQ (G072). Server tính mọi con số; đây chỉ định dạng, nhãn và tô trạng thái. */
import type { StatusTone } from '../../core/status'
import { lockReasonText } from './towerLogic'
import type { DecisionOption, Light, PoolCard, QueueItem, Segment, Severity } from './hubTypes'

interface Labeled {
  readonly label: string
  readonly tone: StatusTone
}

export const SEVERITY: Readonly<Record<Severity, Labeled>> = {
  critical: { label: 'Khẩn', tone: 'danger' },
  high: { label: 'Cao', tone: 'warning' },
  medium: { label: 'Theo dõi', tone: 'info' },
}

export const LIGHT: Readonly<Record<Light, Labeled>> = {
  GREEN: { label: 'Còn dư thời gian', tone: 'success' },
  YELLOW: { label: 'Sát hạn đặt hàng', tone: 'warning' },
  RED: { label: 'Trễ đường biển', tone: 'danger' },
  NONE: { label: 'Chưa có ngày cần', tone: 'neutral' },
}

/** Nhánh của một dòng đơn gọi: Xanh = giữ đủ từ lô đạt chuẩn; Vàng = thiếu nhưng đặt bổ sung còn kịp; Đỏ = thiếu và không kịp. */
export const BRANCH: Readonly<Record<'GREEN' | 'YELLOW' | 'RED', Labeled & { readonly hint: string }>> = {
  GREEN: { label: 'Xanh', tone: 'success', hint: 'Giữ đủ từ lô đạt chuẩn' },
  YELLOW: { label: 'Vàng', tone: 'warning', hint: 'Thiếu, đặt bổ sung vẫn kịp' },
  RED: { label: 'Đỏ', tone: 'danger', hint: 'Thiếu và không kịp lead time' },
}

/** Việc đang chờ của một nhu cầu khi người dùng không có hành động nào. */
export const DEMAND_WAIT: Readonly<Record<string, string>> = {
  IN_POOL: 'Đang chờ chốt rổ MOQ',
  PO_CREATED: 'Đã tạo PO, chờ hàng về',
  RECEIVED: 'Đã nhận hàng',
}

export const ALLOCATION: Readonly<Record<string, Labeled>> = {
  RECEIVED: { label: 'Mới nhận', tone: 'neutral' },
  FULLY_ALLOCATED: { label: 'Đã giữ đủ', tone: 'success' },
  PARTIALLY_ALLOCATED: { label: 'Giữ một phần', tone: 'warning' },
  SHORTAGE: { label: 'Thiếu hàng', tone: 'danger' },
  DELIVERING: { label: 'Đang giao', tone: 'info' },
  COMPLETED: { label: 'Hoàn tất', tone: 'success' },
}

export const DEMAND_STATUS: Readonly<Record<string, Labeled>> = {
  OPEN: { label: 'Chờ xác nhận kho', tone: 'warning' },
  VERIFIED: { label: 'Kho đã xác nhận', tone: 'info' },
  IN_POOL: { label: 'Đang trong rổ', tone: 'info' },
  PO_CREATED: { label: 'Đã tạo PO', tone: 'success' },
  AIR_APPROVAL: { label: 'Chờ duyệt Air', tone: 'warning' },
  RECEIVED: { label: 'Đã nhận hàng', tone: 'success' },
  CANCELLED: { label: 'Đã huỷ', tone: 'neutral' },
}

export const SOURCE: Readonly<Record<string, Labeled>> = {
  CALL_OFF_SHORTAGE: { label: 'Đơn gọi', tone: 'danger' },
  MIN_MAX_TRIGGER: { label: 'Nối Kho Min/Max', tone: 'info' },
}

export const POOL_STATUS: Readonly<Record<string, Labeled>> = {
  OPEN_INTERNAL: { label: 'Rổ nội bộ đang mở', tone: 'info' },
  OPEN_COPURCHASE: { label: 'Mua chung đang mở', tone: 'info' },
  MOQ_MET: { label: 'Đã đủ MOQ', tone: 'success' },
  DEADLINE_ALERT: { label: 'Sát hạn chốt', tone: 'danger' },
  EXCEPTION_APPROVAL: { label: 'Chờ duyệt ngoại lệ', tone: 'warning' },
  LOCKED: { label: 'Đã khoá rổ', tone: 'success' },
  PO_ISSUED: { label: 'Đã sinh PO tổng', tone: 'success' },
}

export const SEGMENT: Readonly<Record<Segment['key'], { label: string; tone: 'required' | 'planned' | 'partner' | 'gap' }>> = {
  INTERNAL_REQUIRED: { label: 'Nội bộ cần mua', tone: 'required' },
  INTERNAL_PLANNED: { label: 'Nội bộ chủ động', tone: 'planned' },
  PARTNER: { label: 'Đối tác cam kết', tone: 'partner' },
  SHORTFALL: { label: 'Còn thiếu so với MOQ', tone: 'gap' },
}

export const OPTION_LABEL: Readonly<Record<DecisionOption['code'], string>> = {
  SELF_ABSORB: 'Tự gánh phần thiếu',
  INTERNAL_POOL: 'Gom thêm nhu cầu nội bộ',
  CO_PURCHASE: 'Mua chung với đối tác',
}
export const RISK_LABEL: Readonly<Record<DecisionOption['risk'], Labeled>> = {
  SELF_ABSORB_TO_MOQ: { label: 'Rủi ro thấp: tự gánh được', tone: 'success' },
  INTERNAL_POOL_OR_COPURCHASE: { label: 'Rủi ro vừa: nên gom hoặc mua chung', tone: 'warning' },
  COPURCHASE_OR_APPROVAL_EXCEPTION: { label: 'Rủi ro cao: cần mua chung hoặc duyệt ngoại lệ', tone: 'danger' },
}

export const DOC_TYPE: Readonly<Record<string, string>> = {
  BID_DECISION: 'Quyết định trúng thầu',
  CONTRACT: 'Hợp đồng',
  ANNEX: 'Phụ lục',
  AUTHORIZATION: 'Giấy uỷ quyền (LOA)',
  REGISTRATION: 'Giấy đăng ký lưu hành',
  GUARANTEE: 'Bảo lãnh thực hiện',
  OTHER: 'Hồ sơ khác',
}
export const DOC_STATUS: Readonly<Record<string, Labeled>> = {
  VERIFIED: { label: 'Đã xác minh', tone: 'success' },
  PENDING: { label: 'Chờ xác minh', tone: 'warning' },
  MISSING: { label: 'Còn thiếu', tone: 'danger' },
}

export const LOT_STATE: Readonly<Record<string, Labeled>> = {
  BELOW_NOW: { label: 'Đã dưới chuẩn Date', tone: 'danger' },
  SOON: { label: 'Sắp dưới chuẩn Date', tone: 'warning' },
}

/** Nhóm hàng đợi hành động theo loại việc (chip lọc trên Control Tower). */
export const QUEUE_GROUPS: readonly { key: string; label: string; kinds: readonly QueueItem['kind'][] }[] = [
  { key: 'all', label: 'Tất cả', kinds: [] },
  { key: 'call_off', label: 'Đơn gọi hàng', kinds: ['CALL_OFF_PENDING', 'CALL_OFF_RED'] },
  { key: 'demand', label: 'Nhu cầu mua', kinds: ['DEMAND'] },
  { key: 'pool', label: 'Rổ MOQ', kinds: ['POOL_DEADLINE'] },
  { key: 'lot', label: 'Lô sắp dưới chuẩn', kinds: ['LOT_WATCH'] },
  { key: 'contract', label: 'Hợp đồng', kinds: ['CONTRACT_EXPIRING'] },
]
export function filterQueue(items: readonly QueueItem[], group: string): QueueItem[] {
  const g = QUEUE_GROUPS.find((x) => x.key === group)
  return g === undefined || g.kinds.length === 0 ? [...items] : items.filter((i) => g.kinds.includes(i.kind))
}
export function countByGroup(items: readonly QueueItem[], group: string): number {
  return filterQueue(items, group).length
}

/** Dòng phụ dưới đèn lead time: phương thức khuyến nghị và hạn đặt đường biển. */
export function leadNote(mode: string, latestPoSea: string | null): string {
  const m = MODE[mode] ?? mode
  const d = latestPoSea === null || latestPoSea === '' ? '' : `${latestPoSea.slice(8, 10)}/${latestPoSea.slice(5, 7)}/${latestPoSea.slice(0, 4)}`
  return d === '' ? `Khuyến nghị: ${m}` : `Khuyến nghị: ${m}. Hạn đặt biển ${d}`
}

const MODE: Readonly<Record<string, string>> = { SEA: 'Đường biển', AIR: 'Hàng không', LOCAL: 'Mua nội địa', '': '—' }
export const ACTION_LABEL: Readonly<Record<string, string>> = {
  CONFIRM_ALLOCATION: 'Xác nhận giữ chỗ',
  VERIFY_STOCK: 'Xác nhận tồn thực tế',
  CREATE_PO: 'Tạo PO',
  ADD_TO_POOL: 'Đưa vào rổ MOQ',
  SUBMIT_AIR: 'Trình duyệt Air',
  APPROVE_AIR: 'Duyệt Air',
}
export const ACTION_DONE: Readonly<Record<string, string>> = {
  CONFIRM_ALLOCATION: 'Đã xác nhận giữ chỗ FEFO',
  VERIFY_STOCK: 'Đã xác nhận tồn thực tế',
  CREATE_PO: 'Đã tạo PO',
  ADD_TO_POOL: 'Đã đưa nhu cầu vào rổ MOQ',
  SUBMIT_AIR: 'Đã trình duyệt Air',
  APPROVE_AIR: 'Đã duyệt Air',
}

/** Số lượng dạng chuỗi thập phân -> nhóm nghìn kiểu VN, bỏ số 0 thừa phía sau. Chuỗi sai trả nguyên văn. */
export function formatQty(text: string | null | undefined): string {
  if (text === null || text === undefined || text === '') return '—'
  const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text.trim())
  if (m === null) return text
  const whole = (m[2] ?? '0').replace(/\B(?=(\d{3})+(?!\d))/g, '.')
  const frac = (m[3] ?? '').replace(/0+$/, '')
  return `${m[1] ?? ''}${whole}${frac === '' ? '' : `,${frac.slice(0, 2)}`}`
}

/** Phần trăm dạng chuỗi -> "58,3%". */
export function formatPct(text: string | null | undefined): string {
  if (text === null || text === undefined || text === '') return '—'
  const n = Number(text)
  if (!Number.isFinite(n)) return text
  return `${(Math.round(n * 10) / 10).toString().replace('.', ',')}%`
}

/** Số tiền lớn dạng chuỗi -> "8,66 tỷ" / "5,05 tỷ" / "320 triệu" để vừa thẻ KPI. Giá trị gốc vẫn hiện ở nơi khác. */
export function compactVnd(text: string | null | undefined): string {
  if (text === null || text === undefined) return '—'
  const n = Number(text)
  if (!Number.isFinite(n)) return '—'
  const abs = Math.abs(n)
  const fmt = (v: number, unit: string): string => `${(Math.round(v * 100) / 100).toString().replace('.', ',')} ${unit}`
  if (abs >= 1e9) return fmt(n / 1e9, 'tỷ')
  if (abs >= 1e6) return fmt(n / 1e6, 'triệu')
  return formatQty(String(Math.round(n)))
}

/** Đếm ngược tới hạn chốt: "Còn 2 ngày 5 giờ" / "Còn 18 giờ" / "Đã quá hạn". Giờ tính từ server (hours_left). */
export function countdown(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return 'Chưa đặt hạn chốt'
  if (hours <= 0) return 'Đã quá hạn chốt'
  const d = Math.floor(hours / 24)
  const h = hours % 24
  if (d === 0) return `Còn ${h} giờ`
  return h === 0 ? `Còn ${d} ngày` : `Còn ${d} ngày ${h} giờ`
}

/** Thanh 4 đoạn: chiều rộng từng đoạn theo % của server, kẹp để tổng không vượt 100. */
export function segmentWidths(segments: readonly Segment[]): { key: Segment['key']; width: number; qty: string }[] {
  let left = 100
  return segments.map((s) => {
    const raw = Number(s.pct)
    const w = Number.isFinite(raw) ? Math.max(0, Math.min(left, raw)) : 0
    left -= w
    return { key: s.key, width: w, qty: s.qty }
  })
}

/** Cột Kanban của rổ: gom 7 trạng thái server thành 4 cột nghiệp vụ. */
export const POOL_COLUMNS: readonly { key: string; label: string; hint: string }[] = [
  { key: 'OPEN', label: 'Đang gom', hint: 'Chưa đủ MOQ' },
  { key: 'READY', label: 'Đã đủ MOQ', hint: 'Sẵn sàng khoá' },
  { key: 'REVIEW', label: 'Chờ duyệt ngoại lệ', hint: 'Cần người duyệt' },
  { key: 'DONE', label: 'Đã khoá / đã sinh PO', hint: 'Không sửa nữa' },
]
export function poolColumn(p: Pick<PoolCard, 'status'>): string {
  switch (p.status) {
    case 'MOQ_MET':
      return 'READY'
    case 'EXCEPTION_APPROVAL':
      return 'REVIEW'
    case 'LOCKED':
    case 'PO_ISSUED':
      return 'DONE'
    default:
      return 'OPEN'
  }
}

/** Mức khẩn của đếm ngược (giờ). Khớp ngưỡng 72 giờ của server. */
export function deadlineTone(hours: number | null | undefined): StatusTone {
  if (hours === null || hours === undefined) return 'neutral'
  if (hours <= 24) return 'danger'
  if (hours <= 72) return 'warning'
  return 'neutral'
}

/** Mã lý do khoá rổ -> câu tiếng Việt (dùng chung với towerLogic). */
export const lockReason = lockReasonText

/** Một hàng đợi bị khoá hành động thì hiện lý do thay vì nút chết. */
export function actionHint(item: Pick<QueueItem, 'action'>): string {
  const a = item.action
  if (a === null) return ''
  return a.allowed ? '' : a.reason
}

/** Hành động đầu tiên người dùng được phép làm trên nhu cầu (nút chính), hoặc null. */
export function primaryAction<T extends { key: string; allowed: boolean }>(actions: readonly T[]): T | null {
  return actions.find((a) => a.allowed) ?? null
}

/** Số ngày còn lại -> nhãn ngắn. */
export function daysText(days: number | null | undefined): string {
  if (days === null || days === undefined) return '—'
  if (days < 0) return `Quá hạn ${-days} ngày`
  if (days === 0) return 'Hôm nay'
  return `Còn ${days} ngày`
}
