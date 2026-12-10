import type { StatusTone } from '../../core/status'

export const STAGE_LABEL: Readonly<Record<string, string>> = {
  NEW: 'Mới',
  CONFIRMED: 'Đã xác nhận',
  PACKING: 'Đang đóng gói',
  SHIPPING: 'Đang giao',
  DELIVERED: 'Đã giao',
  CANCELLED: 'Đã hủy',
  RETURNED: 'Hoàn hàng',
}
export const STAGE_TONE: Readonly<Record<string, StatusTone>> = { NEW: 'info', CONFIRMED: 'info', PACKING: 'warning', SHIPPING: 'warning', DELIVERED: 'success', CANCELLED: 'danger', RETURNED: 'danger' }
export const NEXT_STAGE: Readonly<Record<string, string>> = { NEW: 'CONFIRMED', CONFIRMED: 'PACKING', PACKING: 'SHIPPING' }
export const PAY_LABEL: Readonly<Record<string, string>> = { COD: 'Thu hộ (COD)', DEBT: 'Công nợ', PREPAID: 'Trả trước' }
export const CANCEL_REASONS: Readonly<Record<string, string>> = {
  CUSTOMER_CHANGED_MIND: 'Khách đổi ý',
  OUT_OF_STOCK: 'Hết hàng',
  WRONG_ORDER: 'Lên sai đơn',
  UNPAID_TIMEOUT: 'Quá hạn thanh toán',
  DUPLICATE: 'Trùng đơn',
  OTHER: 'Lý do khác',
}
export const PARTNER_STATUS: Readonly<Record<string, string>> = { PENDING: 'Chờ duyệt', ACTIVE: 'Đang hoạt động', REJECTED: 'Từ chối', LOCKED: 'Đã khóa' }
export const PARTNER_TONE: Readonly<Record<string, StatusTone>> = { PENDING: 'warning', ACTIVE: 'success', REJECTED: 'danger', LOCKED: 'danger' }
export const FREQ_LABEL: Readonly<Record<string, string>> = { WEEKLY: 'Hằng tuần', MONTHLY: 'Hằng tháng', HOLD_UNTIL_MIN: 'Gộp đến khi đủ mức tối thiểu' }
export const BATCH_STATUS: Readonly<Record<string, string>> = { DRAFT: 'Nháp', APPROVED: 'Đã duyệt', PAID: 'Đã chi', CANCELLED: 'Đã hủy' }
export const ENTRY_LABEL: Readonly<Record<string, string>> = { SELLER: 'Người bán', REFERRER: 'Người giới thiệu', ADJUSTMENT: 'Điều chỉnh', FORFEIT: 'Mất phần giữ lại' }
export const ENTRY_STATUS: Readonly<Record<string, string>> = { HELD: 'Giữ lại', PENDING_PAYOUT: 'Chờ chi', BATCHED: 'Đã gom lô', PAID: 'Đã chi', REVERSED: 'Đã hủy' }
export const VOUCHER_KIND: Readonly<Record<string, string>> = { VOUCHER: 'Voucher', GIFT_CARD: 'Thẻ quà tặng', BIRTHDAY: 'Sinh nhật' }
export const VOUCHER_STATUS: Readonly<Record<string, string>> = { ACTIVE: 'Còn hiệu lực', USED: 'Đã dùng', EXPIRED: 'Hết hạn', VOID: 'Đã hủy' }
export const VOUCHER_TONE: Readonly<Record<string, StatusTone>> = { ACTIVE: 'success', USED: 'neutral', EXPIRED: 'warning', VOID: 'danger' }
export const SUB_FREQ: Readonly<Record<string, string>> = { WEEKLY: 'Hằng tuần', BIWEEKLY: '2 tuần một lần', MONTHLY: 'Hằng tháng', EVERY_N_DAYS: 'Mỗi N ngày' }
export const SUB_STATUS: Readonly<Record<string, string>> = { ACTIVE: 'Đang chạy', PAUSED: 'Tạm dừng', ENDED: 'Đã kết thúc' }
export const PHASE_LABEL: Readonly<Record<string, string>> = { RUNNING: 'Đang chạy', UPCOMING: 'Sắp diễn ra', EXPIRED: 'Hết hạn', OFF: 'Nháp / tắt' }
export const PHASE_TONE: Readonly<Record<string, StatusTone>> = { RUNNING: 'success', UPCOMING: 'info', EXPIRED: 'warning', OFF: 'neutral' }

interface LineInput {
  item: string
  qty_tui: string
}

/** Dòng hàng hợp lệ: có mã hàng và số Túi là số dương (chuỗi thập phân, không dùng float). */
export function cleanLines(rows: readonly LineInput[]): { lines: LineInput[]; error: string | null } {
  const lines: LineInput[] = []
  for (const r of rows) {
    const item = r.item.trim()
    const qty = r.qty_tui.trim().replace(',', '.')
    if (item === '' && qty === '') continue
    if (item === '' || !/^\d+(\.\d+)?$/.test(qty) || /^0+(\.0+)?$/.test(qty)) return { lines: [], error: 'Mỗi dòng cần mã hàng và số Túi lớn hơn 0' }
    lines.push({ item, qty_tui: qty })
  }
  return lines.length === 0 ? { lines, error: 'Thêm ít nhất một dòng hàng' } : { lines, error: null }
}

/** CSV an toàn: bao nháy kép, chống công thức (=, +, -, @) khi mở bằng bảng tính. */
export function toCsv(rows: readonly Record<string, unknown>[], cols: readonly string[]): string {
  const esc = (v: unknown): string => {
    let s = v === null || v === undefined ? '' : String(v)
    if (/^[=+\-@]/.test(s)) s = `'${s}`
    return `"${s.replace(/"/g, '""')}"`
  }
  return [cols.map(esc).join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\r\n')
}

/** Che số tài khoản: chỉ hiện 4 số cuối. */
export function maskAccount(v: string | null | undefined): string {
  const s = v ?? ''
  return s === '' ? '—' : `${'•'.repeat(Math.max(s.length - 4, 0))}${s.slice(-4)}`
}

interface TierInput {
  name: string
  min_bags: string
}

/** Bậc tích luỹ: tên không trống, ngưỡng tăng ngặt (như backend `validate_tiers`). Trả lỗi hoặc null. */
export function tierError(tiers: readonly TierInput[]): string | null {
  let last = -1
  for (const t of tiers) {
    if (t.name.trim() === '') return 'Mỗi bậc cần có tên'
    const n = Number(t.min_bags)
    if (t.min_bags.trim() === '' || !Number.isFinite(n) || n < 0) return 'Ngưỡng Túi phải là số không âm'
    if (n <= last) return 'Ngưỡng Túi phải tăng dần'
    last = n
  }
  return tiers.length > 12 ? 'Tối đa 12 bậc' : null
}

