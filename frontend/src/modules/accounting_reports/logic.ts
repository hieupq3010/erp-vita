import { fold } from '../../core/format'
import { centsToString, stringToCents } from '../../core/money'
import type { ReportName, ReportResult, SummaryGroup } from './types'

export const REPORT_LABEL: Readonly<Record<ReportName, string>> = {
  cash_book: 'Sổ quỹ tiền mặt',
  bank_book: 'Sổ tiền gửi ngân hàng',
  receivable: 'Công nợ phải thu',
  revenue_expense: 'Doanh thu - chi phí',
  cash_flow: 'Dòng tiền',
  payable: 'Công nợ phải trả',
  sales_invoices: 'Bảng kê hóa đơn bán ra',
  sales_summary: 'Doanh thu bán hàng',
  stock_movement: 'Nhập - xuất - tồn',
}

export const GROUP_LABEL: Readonly<Record<SummaryGroup, string>> = {
  item: 'Theo sản phẩm',
  day: 'Theo ngày',
  channel: 'Theo kênh',
}
export const GROUPS = Object.keys(GROUP_LABEL) as SummaryGroup[]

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

const NUM = /^-?\d+(\.\d+)?$/

/** Ô số (chuỗi thập phân do server trả) căn phải. */
export function isNumericCell(value: string): boolean {
  return NUM.test(value)
}

/** Số có dấu chấm nghìn, giữ nguyên phần thập phân; không dùng float. "1234567.50" -> "1.234.567,50". */
export function formatCell(value: string): string {
  if (!NUM.test(value)) return value
  const neg = value.startsWith('-')
  const [ip = '0', fp] = (neg ? value.slice(1) : value).split('.')
  const whole = ip.replace(/\B(?=(\d{3})+(?!\d))/g, '.')
  const frac = fp !== undefined && /[1-9]/.test(fp) ? `,${fp.replace(/0+$/, '')}` : ''
  return `${neg ? '-' : ''}${whole}${frac}`
}

/** Lọc dòng theo ô chữ chứa từ khoá (không phân biệt dấu/hoa thường); dòng tổng luôn giữ nguyên. */
export function filterRows(rows: readonly (readonly string[])[], query: string): string[][] {
  const q = fold(query.trim())
  if (q === '') return rows.map((r) => [...r])
  return rows.filter((r) => r.some((c) => fold(c).includes(q))).map((r) => [...r])
}
