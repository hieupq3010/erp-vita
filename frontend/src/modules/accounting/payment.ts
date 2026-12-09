import { parseDec, stringToCents } from '../../core/money'

interface DueRow {
  readonly name: string
  readonly creation: string
  readonly outstanding: string
}

/**
 * Danh sách [hoá đơn, còn nợ] gửi lên simulate_payment, theo thứ tự FIFO (hoá đơn cũ nhất trước).
 * Bỏ dòng còn nợ = 0; dòng sai định dạng hoặc âm trả lỗi để người dùng sửa (server cũng từ chối số âm).
 */
export function outstandingPairs(rows: readonly DueRow[]): { pairs: [string, string][]; error: string | null } {
  const ordered = [...rows].sort((a, b) => (a.creation === b.creation ? a.name.localeCompare(b.name) : a.creation.localeCompare(b.creation)))
  const pairs: [string, string][] = []
  for (const r of ordered) {
    const c = stringToCents(r.outstanding)
    if (c === null || c < 0n) return { pairs: [], error: `Số còn nợ của ${r.name} không hợp lệ` }
    if (c > 0n) pairs.push([r.name, r.outstanding.trim()])
  }
  return { pairs, error: null }
}

/** Số tiền thanh toán phải là số thập phân không âm. */
export function paymentError(raw: string | number | null | undefined): string | null {
  const text = String(raw ?? '')
  const d = parseDec(text)
  if (text.trim() === '') return 'Nhập số tiền thanh toán'
  if (d === null || d.n < 0n) return 'Số tiền thanh toán không hợp lệ'
  return null
}
