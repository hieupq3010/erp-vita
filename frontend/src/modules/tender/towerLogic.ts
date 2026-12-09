/** Logic hiển thị thuần cho các màn Thầu/MOQ. Server tính lại mọi con số; đây chỉ kiểm nhập và tô trạng thái. */
import { parseDec } from '../../core/money'
import type { StatusTone } from '../../core/status'
import { monthsFromText, ratioFromPercent } from './fefo'
import type { Light, LineInput, PoolLineRow } from './towerTypes'

export const LIGHT_INFO: Readonly<Record<Light, { label: string; tone: StatusTone }>> = {
  GREEN: { label: 'Còn dư thời gian', tone: 'success' },
  YELLOW: { label: 'Sát hạn đặt hàng', tone: 'warning' },
  RED: { label: 'Trễ đường biển', tone: 'danger' },
  NONE: { label: 'Chưa đặt ngày cần', tone: 'neutral' },
}

export const MODE_LABEL: Readonly<Record<string, string>> = { SEA: 'Đường biển', AIR: 'Đường hàng không', LOCAL: 'Mua nội địa', '': '—' }
export const STRATEGY_LABEL: Readonly<Record<string, string>> = { MTS_MIN_MAX: 'Tồn kho Min/Max', MTO_TENDER: 'Mua theo thầu' }
export const PARTICIPANT_LABEL: Readonly<Record<string, string>> = {
  INTERNAL_DEMAND: 'Nội bộ - nhu cầu',
  INTERNAL_PROACTIVE: 'Nội bộ - chủ động',
  EXTERNAL_PARTNER: 'Đối tác ngoài',
}
export const COMMIT_LABEL: Readonly<Record<string, string>> = { PROPOSED: 'Đề xuất', CONFIRMED: 'Đã xác nhận', DEPOSITED: 'Đã đặt cọc', WITHDRAWN: 'Đã rút' }
export const COMMIT_TONE: Readonly<Record<string, StatusTone>> = { PROPOSED: 'neutral', CONFIRMED: 'info', DEPOSITED: 'success', WITHDRAWN: 'danger' }
export const METHOD_LABEL: Readonly<Record<string, string>> = { FOB_VALUE: 'Theo giá trị FOB', WEIGHT: 'Theo trọng lượng', CBM: 'Theo thể tích (CBM)' }
const LOCK_REASON: Readonly<Record<string, string>> = {
  MISSING_IMPORTER_ENTITY: 'Chưa có pháp nhân nhập khẩu',
  PARTNER_NOT_CONFIRMED: 'Có đối tác ngoài chưa xác nhận hoặc chưa đặt cọc',
  MOQ_NOT_MET: 'Chưa đạt MOQ hoặc MOV',
}
export const DOC_STATUS_LABEL: Readonly<Record<string, string>> = { VERIFIED: 'Đã xác minh', PENDING: 'Chờ xác minh', MISSING: 'Chưa có', REJECTED: 'Bị từ chối' }

export function lockReasonText(code: string): string {
  return LOCK_REASON[code] ?? code
}

/** Chiều rộng thanh tiến độ 0..100 từ chuỗi phần trăm của server. */
export function barPct(text: string): number {
  const n = Number(text)
  return Number.isFinite(n) ? Math.max(0, Math.min(100, n)) : 0
}

/** Số thập phân không âm hợp lệ (chuỗi); rỗng hoặc sai trả null. */
export function nonNegative(text: string): string | null {
  const t = text.trim()
  if (t === '') return null
  const d = parseDec(t)
  return d !== null && d.n >= 0n && !t.startsWith('-') ? t : null
}

/** Số thập phân có dấu, khác 0 (phụ lục: số âm = giảm). */
export function signedNonZero(text: string): string | null {
  const t = text.trim()
  const d = parseDec(t)
  return d !== null && d.n !== 0n ? t : null
}

/** Cộng các chuỗi thập phân bằng BigInt (không dùng float); phần tử sai bị bỏ qua. */
export function sumDecimal(values: readonly string[]): string {
  const parsed = values.map((v) => parseDec(v)).filter((d): d is NonNullable<typeof d> => d !== null)
  const scale = parsed.reduce((m, d) => Math.max(m, d.s), 0)
  const total = parsed.reduce((a, d) => a + d.n * 10n ** BigInt(scale - d.s), 0n)
  if (scale === 0) return total.toString()
  const neg = total < 0n
  const digits = (neg ? -total : total).toString().padStart(scale + 1, '0')
  const out = `${digits.slice(0, digits.length - scale)}.${digits.slice(digits.length - scale)}`.replace(/\.?0+$/, '')
  return neg ? `-${out}` : out
}

/** Tổng phân bổ == tổng gốc (bất biến Largest Remainder). */
export function isBalanced(amount: string, parts: readonly string[]): boolean {
  return sumDecimal(parts) === sumDecimal([amount])
}

/** Đối tác ngoài chỉ tính khi đã xác nhận/đặt cọc; dòng đã rút không tính. Khớp domain/tower.pool_totals. */
export function counted(l: Pick<LineInput, 'participant_type' | 'commitment_status'>): boolean {
  if (l.commitment_status === 'WITHDRAWN') return false
  return !(l.participant_type === 'EXTERNAL_PARTNER' && l.commitment_status !== 'CONFIRMED' && l.commitment_status !== 'DEPOSITED')
}

export function draftTotals(lines: readonly LineInput[]): { qty: string; value: string } {
  const on = lines.filter(counted)
  return { qty: sumDecimal(on.map((l) => l.qty)), value: sumDecimal(on.map((l) => l.fob_value)) }
}

export function emptyLine(): LineInput {
  return { participant: '', participant_type: 'INTERNAL_DEMAND', commitment_status: 'PROPOSED', item: '', qty: '', fob_value: '', weight_kg: '', volume_cbm: '' }
}

export function toInput(l: PoolLineRow): LineInput {
  return { participant: l.participant, participant_type: l.participant_type, commitment_status: l.commitment_status, item: l.item, qty: l.qty, fob_value: l.fob_value, weight_kg: l.weight_kg, volume_cbm: l.volume_cbm }
}

/** Kiểm các dòng rổ trước khi lưu; trả thông báo tiếng Việt hoặc null. */
export function validateLines(lines: readonly LineInput[]): string | null {
  for (const [i, l] of lines.entries()) {
    if (l.participant.trim() === '') return `Dòng ${i + 1}: nhập tên bên tham gia`
    for (const [k, label] of [['qty', 'số lượng'], ['fob_value', 'giá trị FOB'], ['weight_kg', 'trọng lượng'], ['volume_cbm', 'thể tích']] as const) {
      const v = l[k].trim()
      if (v !== '' && nonNegative(v) === null) return `Dòng ${i + 1}: ${label} phải là số không âm`
    }
  }
  return null
}

export function cleanLines(lines: readonly LineInput[]): LineInput[] {
  const z = (v: string): string => (v.trim() === '' ? '0' : v.trim())
  return lines.map((l) => ({ ...l, participant: l.participant.trim(), qty: z(l.qty), fob_value: z(l.fob_value), weight_kg: z(l.weight_kg), volume_cbm: z(l.volume_cbm) }))
}

/** Yêu cầu hạn dùng gửi server; null kèm lỗi khi nhập sai. */
export function requirementOf(minMonths: string, minRatioPct: string, full: boolean): { value: Record<string, unknown> | null; error: string | null } {
  const m = monthsFromText(minMonths)
  if (m === null) return { value: null, error: 'Số tháng hạn dùng phải là số không âm' }
  const r = ratioFromPercent(minRatioPct)
  if (r === null) return { value: null, error: 'Tỷ lệ hạn dùng phải trong khoảng 0 đến 100' }
  return { value: { min_months: m, min_ratio: r, require_full_compliance: full }, error: null }
}
