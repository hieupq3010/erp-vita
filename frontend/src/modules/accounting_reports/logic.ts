import { centsToString, stringToCents } from '../../core/money'
import type { ReportName, ReportResult } from './types'

export const REPORT_LABEL: Readonly<Record<ReportName, string>> = {
  cash_book: 'Sổ quỹ tiền mặt',
  bank_book: 'Sổ tiền gửi ngân hàng',
  receivable: 'Công nợ phải thu',
  revenue_expense: 'Doanh thu - chi phí',
  cash_flow: 'Dòng tiền',
}

export const REPORT_NAMES = Object.keys(REPORT_LABEL) as ReportName[]

const DANGEROUS = /^[=+\-@\t\r]/
const NUMERIC = /^-?\d+(\.\d+)?$/

/** Chống formula injection: ô chữ bắt đầu bằng = + - @ (không phải số) được thêm dấu nháy đơn. */
export function safeCell(value: string): string {
  return DANGEROUS.test(value) && !NUMERIC.test(value) ? `'${value}` : value
}

function csvField(value: string): string {
  const v = safeCell(value)
  return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
}

/** Dòng tổng đặt trên cùng (như màn hình), tiếp theo các dòng dữ liệu. */
export function toCsv(r: ReportResult): string {
  const lines = [r.columns, ...(r.totals.length > 0 ? [r.totals] : []), ...r.rows]
  return lines.map((row) => row.map(csvField).join(',')).join('\n')
}

/** Kiểm tổng cột số bằng tổng các dòng (cho cột chỉ số `col`); null nếu có ô không phải số. */
export function columnSum(rows: readonly (readonly string[])[], col: number): string | null {
  let sum = 0n
  for (const row of rows) {
    const c = stringToCents(row[col] ?? '')
    if (c === null) return null
    sum += c
  }
  return centsToString(sum)
}

export function validateRange(start: string, end: string): string | null {
  const iso = /^\d{4}-\d{2}-\d{2}$/
  if (!iso.test(start) || !iso.test(end)) return 'Chọn khoảng ngày hợp lệ.'
  if (end < start) return 'Ngày kết thúc phải sau ngày bắt đầu.'
  return null
}
