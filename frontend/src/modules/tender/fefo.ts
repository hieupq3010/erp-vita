const REJECT_REASONS: Readonly<Record<string, string>> = {
  EXPIRED_AT_DELIVERY: 'Hết hạn trước ngày giao',
  EXPIRY_BELOW_MONTHS: 'Hạn dùng còn ít hơn số tháng tối thiểu',
  EXPIRY_BELOW_RATIO: 'Hạn dùng còn dưới tỷ lệ tối thiểu',
  MISSING_CO: 'Thiếu CO đã xác minh',
  MISSING_CQ: 'Thiếu CQ đã xác minh',
  MISSING_REG_NO: 'Thiếu số đăng ký',
}

export const POOL_REASONS: Readonly<Record<string, string>> = {
  MISSING_IMPORTER_ENTITY: 'Chưa có pháp nhân nhập khẩu',
  PARTNER_NOT_CONFIRMED: 'Có đối tác ngoài chưa xác nhận hoặc chưa đặt cọc',
  MOQ_NOT_MET: 'Chưa đạt MOQ hoặc MOV (và chưa có ngoại lệ được duyệt)',
}

interface RejectedLot {
  readonly batch: string
  readonly warehouse: string
  readonly reasons: string[]
}

/** Khoá bị loại có dạng "lô|kho"; đổi sang dòng hiển thị với lý do tiếng Việt (mã lạ giữ nguyên). */
export function mapRejected(rejected: Readonly<Record<string, readonly string[]>>): RejectedLot[] {
  return Object.entries(rejected)
    .map(([key, why]) => {
      const [batch = key, warehouse = ''] = key.split('|')
      return { batch, warehouse, reasons: why.map((c) => REJECT_REASONS[c] ?? c) }
    })
    .sort((a, b) => a.batch.localeCompare(b.batch))
}

/** Tỷ lệ nhập dạng phần trăm (0..100) đổi về chuỗi thập phân 0..1 cho backend (Decimal, không float). Rỗng = 0. */
export function ratioFromPercent(text: string): string | null {
  const t = text.trim()
  if (t === '') return '0'
  if (!/^\d+(\.\d{1,4})?$/.test(t)) return null
  const [intPart = '0', frac = ''] = t.split('.')
  if (Number(intPart) > 100 || (Number(intPart) === 100 && Number(frac) > 0)) return null
  const digits = (intPart + frac).replace(/^0+(?=\d)/, '')
  const scale = frac.length + 2
  const padded = digits.padStart(scale + 1, '0')
  const out = `${padded.slice(0, padded.length - scale)}.${padded.slice(padded.length - scale)}`
  return out.replace(/\.?0+$/, '') || '0'
}

/** Số tháng tối thiểu: số thập phân không âm, rỗng = 0. */
export function monthsFromText(text: string): string | null {
  const t = text.trim()
  if (t === '') return '0'
  return /^\d+(\.\d+)?$/.test(t) ? t : null
}
