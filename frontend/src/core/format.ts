import { formatVnd } from './money'
import type { CellFormat } from './docConfig'

/** "2026-12-09" hoặc "2026-12-09 10:30:00" -> "09/12/2026" (kèm giờ nếu có). Không dùng Date để khỏi lệch múi giờ. */
export function formatDate(value: unknown, withTime = false): string {
  const t = value === null || value === undefined ? '' : String(value)
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(t)
  if (!m) return t === '' ? '—' : t
  const date = `${m[3]}/${m[2]}/${m[1]}`
  return withTime && m[4] !== undefined ? `${date} ${m[4]}:${m[5]}` : date
}

export function formatCell(value: unknown, format: CellFormat = 'text', labels?: Readonly<Record<string, string>>): string {
  if (format === 'money') return formatVnd(value === null || value === undefined ? null : String(value))
  if (format === 'date') return formatDate(value)
  if (format === 'datetime') return formatDate(value, true)
  if (format === 'bool') return value === 1 || value === true || value === '1' ? 'Có' : 'Không'
  if (value === null || value === undefined || value === '') return '—'
  const text = String(value)
  return labels?.[text] ?? text
}

function csvCell(v: string): string {
  return /[",\n\r]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
}

/** CSV UTF-8 để xuất danh sách (cần quyền export). */
export function toCsv(rows: readonly Record<string, unknown>[], columns: readonly { key: string; label: string }[]): string {
  const head = columns.map((c) => csvCell(c.label)).join(',')
  const body = rows.map((r) => columns.map((c) => csvCell(r[c.key] === null || r[c.key] === undefined ? '' : String(r[c.key]))).join(','))
  return [head, ...body].join('\r\n')
}

/** Bỏ dấu tiếng Việt và hạ chữ thường để tìm kiếm không cần gõ dấu. */
export function fold(t: string): string {
  return t.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').toLowerCase()
}
