/** Logic thuần của màn Nhập sao kê: kiểm tra ánh xạ, lọc dòng Dry-Run, mã hóa tệp. Server vẫn là nơi chốt. */
import type { LineStatus, StatementField, StatementLine, StatementMapping, StatementMode, StatementPreview } from './types'

const MAX_FILE_BYTES = 2 * 1024 * 1024

export const FIELD_LABEL: Readonly<Record<StatementField, string>> = {
  date: 'Ngày giao dịch',
  description: 'Nội dung',
  reference: 'Số tham chiếu',
  debit: 'Ghi nợ (tiền ra)',
  credit: 'Ghi có (tiền vào)',
  amount: 'Số tiền (có dấu)',
  balance: 'Số dư sau giao dịch',
}

export const STATUS_LABEL: Readonly<Record<LineStatus, string>> = { OK: 'Hợp lệ', ERROR: 'Lỗi', DUPLICATE: 'Trùng' }
export const STATUS_TONE: Readonly<Record<LineStatus, 'success' | 'danger' | 'warning'>> = { OK: 'success', ERROR: 'danger', DUPLICATE: 'warning' }

/** Các trường hiển thị ở bước ánh xạ theo chế độ: tách Ghi nợ/Ghi có hoặc một cột có dấu. */
export function fieldsFor(mode: StatementMode): StatementField[] {
  return mode === 'SPLIT' ? ['date', 'description', 'reference', 'debit', 'credit', 'balance'] : ['date', 'description', 'reference', 'amount', 'balance']
}

export function validateMapping(m: StatementMapping, mode: StatementMode): string | null {
  if (m.date === null) return 'Chọn cột Ngày giao dịch.'
  if (mode === 'SPLIT' && m.debit === null && m.credit === null) return 'Chọn ít nhất một cột Ghi nợ hoặc Ghi có.'
  if (mode === 'SIGNED' && m.amount === null) return 'Chọn cột Số tiền.'
  return null
}

export function checkFile(name: string, size: number): string | null {
  if (!/\.(csv|xlsx)$/i.test(name)) return 'Chỉ nhận tệp .csv hoặc .xlsx.'
  if (size <= 0) return 'Tệp rỗng.'
  if (size > MAX_FILE_BYTES) return 'Tệp lớn hơn 2 MB.'
  return null
}

export function toBase64(bytes: Uint8Array): string {
  let bin = ''
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(bin)
}

export function filterLines(lines: readonly StatementLine[], status: LineStatus | 'ALL'): StatementLine[] {
  return status === 'ALL' ? [...lines] : lines.filter((l) => l.status === status)
}

/** Chỉ cho ghi sổ khi có dòng hợp lệ và quỹ không âm sau khi ghi (server vẫn kiểm lại và khóa sổ). */
export function canCommit(p: StatementPreview): boolean {
  return p.ok > 0 && !p.insufficient_funds
}

export function lineProblem(l: StatementLine): string {
  const parts = [...l.errors.map((e) => ERROR_TEXT[e] ?? e), ...l.warnings.map((w) => WARNING_TEXT[w] ?? w)]
  return l.status === 'DUPLICATE' ? 'Đã có trong sổ (cùng ngày, số tiền, nội dung)' : parts.join('; ')
}

const ERROR_TEXT: Readonly<Record<string, string>> = {
  date: 'Ngày không hợp lệ',
  date_in_future: 'Ngày ở tương lai',
  amount: 'Số tiền không hợp lệ',
  both_sides: 'Có cả ghi nợ và ghi có',
  balance: 'Số dư không hợp lệ',
}
const WARNING_TEXT: Readonly<Record<string, string>> = {
  repeated_in_file: 'Dòng giống hệt xuất hiện nhiều lần trong tệp',
  balance_gap: 'Số dư sau giao dịch lệch so với dòng trước',
}
