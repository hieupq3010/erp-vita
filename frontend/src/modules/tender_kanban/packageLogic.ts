/** Kiểm nhập hồ sơ gói thầu ở FE; server luôn kiểm lại. */
import { parseDec } from '../../core/money'
import type { PackageFields, TaskRowIn } from './packageTypes'

export const MAX_WATCHERS = 30
export const MAX_TASKS = 20
const MAX_TITLE = 140

export function emptyFields(): PackageFields {
  return { tender_name: '', customer: '', notice_no: '', bid_close: '', bid_value: '', guarantee_amount: '', guarantee_bank: '' }
}

function money(text: string): { n: bigint; s: number } | null | 'bad' {
  const t = text.trim()
  if (t === '') return null
  const d = parseDec(t)
  return d === null || d.n < 0n || t.startsWith('-') ? 'bad' : d
}

function greater(a: { n: bigint; s: number }, b: { n: bigint; s: number }): boolean {
  const s = Math.max(a.s, b.s)
  return a.n * 10n ** BigInt(s - a.s) > b.n * 10n ** BigInt(s - b.s)
}

/** Trả thông báo lỗi tiếng Việt hoặc null nếu hợp lệ. */
export function validateFields(f: PackageFields): string | null {
  if (f.tender_name.trim() === '') return 'Tên gói thầu bắt buộc'
  if (f.tender_name.trim().length > MAX_TITLE) return `Tên gói thầu tối đa ${MAX_TITLE} ký tự`
  if (f.customer.trim() === '') return 'Đơn vị mời thầu bắt buộc'
  const v = money(f.bid_value)
  const g = money(f.guarantee_amount)
  if (v === 'bad') return 'Giá trị gói thầu phải là số không âm'
  if (g === 'bad') return 'Bảo lãnh dự thầu phải là số không âm'
  if (v !== null && g !== null && greater(g, v)) return 'Bảo lãnh dự thầu không được lớn hơn giá trị gói thầu'
  return null
}

/** Bỏ trường rỗng để server không ghi đè; chuẩn hoá khoảng trắng. */
export function fieldsPayload(f: PackageFields): Partial<PackageFields> {
  const out: Partial<PackageFields> = {}
  for (const k of Object.keys(f) as (keyof PackageFields)[]) {
    const v = f[k].trim()
    if (v !== '') out[k] = v
  }
  return out
}

/** Danh sách người quan sát: tách theo dấu phẩy/xuống dòng, bỏ trùng, bỏ người đã phụ trách. */
export function parseWatchers(text: string, exclude: readonly string[]): string[] {
  const seen: string[] = []
  for (const part of text.split(/[\n,;]+/)) {
    const u = part.trim()
    if (u !== '' && !exclude.includes(u) && !seen.includes(u)) seen.push(u)
  }
  return seen
}

export function validateWatchers(list: readonly string[]): string | null {
  return list.length > MAX_WATCHERS ? `Tối đa ${MAX_WATCHERS} người quan sát (đang ${list.length})` : null
}

export function validateTaskRows(rows: readonly TaskRowIn[]): string | null {
  if (rows.length === 0) return 'Chưa có việc nào để giao'
  if (rows.length > MAX_TASKS) return `Tối đa ${MAX_TASKS} việc mỗi lần giao (đang ${rows.length})`
  for (const [i, r] of rows.entries()) {
    if (r.title.trim() === '') return `Dòng ${i + 1}: nhập tiêu đề việc`
    if (r.title.trim().length > MAX_TITLE) return `Dòng ${i + 1}: tiêu đề tối đa ${MAX_TITLE} ký tự`
  }
  return null
}
