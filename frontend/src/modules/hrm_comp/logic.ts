import { centsToString, stringToCents } from '../../core/money'
import type { DayCell, IncomeSheet, PeriodState, PolicyStatus } from './types'

export const PERIOD_STATE_LABEL: Readonly<Record<PeriodState, string>> = {
  OPEN: 'Đang mở',
  CLOSED: 'Đã chốt công',
  LOCKED: 'Đã khóa kỳ',
}

export const POLICY_STATUS_LABEL: Readonly<Record<PolicyStatus, string>> = {
  DRAFT: 'Bản nháp',
  PUBLISHED: 'Đang hiệu lực',
  RETIRED: 'Đã thay thế',
}

export const DAY_STATUS_LABEL: Readonly<Record<string, string>> = {
  NOT_APPLICABLE: 'Chưa áp dụng',
  HOLIDAY: 'Nghỉ lễ',
  WEEKEND: 'Cuối tuần',
  BUSINESS_TRIP: 'Công tác',
  LEAVE: 'Nghỉ phép',
  EXEMPT: 'Miễn chấm công',
  NOT_YET: 'Chưa tới',
  NOT_CHECKED_YET: 'Chưa chấm',
  ABSENT: 'Vắng',
  WORKING: 'Đang làm',
  MISSING_OUT: 'Thiếu chấm ra',
  HALF: 'Nửa công',
  SHORT: 'Thiếu giờ',
  LATE: 'Đi muộn',
  EARLY: 'Về sớm',
  LATE_EARLY: 'Đi muộn, về sớm',
  FULL: 'Đủ công',
  HALF_LEAVE: 'Nửa ngày phép',
}

const PERIOD_RE = /^(\d{4})-(0[1-9]|1[0-2])$/

export function isPeriod(text: string): boolean {
  return PERIOD_RE.test(text)
}

export function periodOf(d: Date): string {
  return `${d.getFullYear().toString().padStart(4, '0')}-${(d.getMonth() + 1).toString().padStart(2, '0')}`
}

export function shiftPeriod(period: string, delta: number): string | null {
  const m = PERIOD_RE.exec(period)
  if (m === null) return null
  const idx = Number(m[1]) * 12 + (Number(m[2]) - 1) + delta
  const y = Math.floor(idx / 12)
  return `${y.toString().padStart(4, '0')}-${((idx % 12) + 1).toString().padStart(2, '0')}`
}

export function daysInPeriod(period: string): number {
  const m = PERIOD_RE.exec(period)
  if (m === null) return 0
  return new Date(Date.UTC(Number(m[1]), Number(m[2]), 0)).getUTCDate()
}

/** Thứ Bảy/Chủ nhật của ngày `day` (1-based) trong kỳ. */
export function isWeekend(period: string, day: number): boolean {
  const m = PERIOD_RE.exec(period)
  if (m === null) return false
  const dow = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, day)).getUTCDay()
  return dow === 0 || dow === 6
}

/** Chỉ kỳ đang mở mới được ghi (bổ sung lần chấm); server vẫn là nơi chặn thật. */
export function canEditPeriod(state: PeriodState): boolean {
  return state === 'OPEN'
}

/** Chốt chỉ từ OPEN; khóa chỉ từ CLOSED; mở lại cần lock_unlock. */
export function nextActions(state: PeriodState, canLockUnlock: boolean): readonly ('close' | 'lock' | 'unlock')[] {
  if (state === 'OPEN') return ['close']
  const base: ('close' | 'lock' | 'unlock')[] = state === 'CLOSED' ? ['lock'] : []
  return canLockUnlock ? [...base, 'unlock'] : base
}

/** Tổng công đếm (không gồm nghỉ phép) của các ngày, chuỗi thập phân 2 chữ số. */
export function totalCounted(days: readonly DayCell[]): string {
  let sum = 0n
  for (const d of days) sum += stringToCents(d.counted) ?? 0n
  return centsToString(sum)
}

/** Công hưởng phép = min(công chuẩn, tổng công + nghỉ phép); không âm. */
export function entitledCong(tongCong: string, congPhep: string, standard: string): string | null {
  const t = stringToCents(tongCong)
  const p = stringToCents(congPhep)
  const s = stringToCents(standard)
  if (t === null || p === null || s === null) return null
  const v = t + p
  return centsToString(v < 0n ? 0n : v > s ? s : v)
}

/** Bổ sung lần chấm: lý do bắt buộc (trừ admin), không ở tương lai. Trả thông báo lỗi hoặc null. */
export function validateSupplement(reason: string, atIso: string, nowIso: string, isAdmin: boolean): string | null {
  const at = Date.parse(atIso)
  const now = Date.parse(nowIso)
  if (Number.isNaN(at)) return 'Thời điểm không hợp lệ.'
  if (!Number.isNaN(now) && at > now) return 'Không bổ sung lần chấm ở tương lai.'
  if (!isAdmin && reason.trim() === '') return 'Bắt buộc nhập lý do.'
  return null
}

// ---- Lương thưởng ----

/** gross - pit == net (không float). */
export function netConsistent(s: Pick<IncomeSheet, 'gross' | 'net'>, pit: string): boolean {
  const g = stringToCents(s.gross)
  const n = stringToCents(s.net)
  const p = stringToCents(pit)
  return g !== null && n !== null && p !== null && g - p === n
}

export function sumMoney(values: readonly string[]): string | null {
  let sum = 0n
  for (const v of values) {
    const c = stringToCents(v)
    if (c === null) return null
    sum += c
  }
  return centsToString(sum)
}

/** Chia `total` (VND nguyên) thành n phần bằng nhau; phần dư dồn cho các phần đầu (Largest Remainder). */
export function splitEven(total: string, n: number): string[] | null {
  const c = stringToCents(total)
  if (c === null || n <= 0 || !Number.isInteger(n) || c < 0n || c % 100n !== 0n) return null
  const units = c / 100n
  const base = units / BigInt(n)
  const extra = Number(units % BigInt(n))
  return Array.from({ length: n }, (_, i) => (base + (i < extra ? 1n : 0n)).toString())
}

interface RunRowInput {
  employee: string
  base_salary: string
  metrics?: Record<string, string>
  manual_lines?: Record<string, string>
  pit?: string
}

/** Nhập JSON các dòng chạy lương; trả danh sách hợp lệ hoặc thông báo lỗi. */
export function parseRunRows(text: string): { rows: RunRowInput[] } | { error: string } {
  let data: unknown
  try {
    data = JSON.parse(text)
  } catch {
    return { error: 'JSON không hợp lệ.' }
  }
  if (!Array.isArray(data)) return { error: 'Cần một mảng các dòng.' }
  const rows: RunRowInput[] = []
  const seen = new Set<string>()
  for (const item of data as unknown[]) {
    if (typeof item !== 'object' || item === null) return { error: 'Dòng sai định dạng.' }
    const r = item as Record<string, unknown>
    const emp = r['employee']
    const base = r['base_salary']
    if (typeof emp !== 'string' || emp.trim() === '') return { error: 'Thiếu mã nhân viên.' }
    if (seen.has(emp)) return { error: `Trùng nhân viên ${emp} (mỗi kỳ chỉ một dòng).` }
    if (typeof base !== 'string' || stringToCents(base) === null || (stringToCents(base) ?? 0n) < 0n) return { error: `Lương cứng của ${emp} không hợp lệ.` }
    seen.add(emp)
    rows.push(item as RunRowInput)
  }
  return { rows }
}

// ---- Chính sách ----

export function percentRead(required: number, read: number): number {
  if (required <= 0) return 100
  return Math.floor((Math.min(read, required) * 100) / required)
}

/** Nội dung chỉ sửa được khi còn là bản nháp (bản đã publish bất biến). */
export function canEditVersion(status: PolicyStatus): boolean {
  return status === 'DRAFT'
}

export function needsAck(pending: readonly { policy_code: string; version: number }[], code: string, version: number): boolean {
  return pending.some((p) => p.policy_code === code && p.version === version)
}

/** Gom các ngày của kỳ thành tuần (thứ Hai đầu tuần) để hiển thị lưới tháng cá nhân. */
export function groupByWeek<T extends { day: string }>(days: readonly T[]): T[][] {
  const weeks: T[][] = []
  for (const d of days) {
    const dow = new Date(`${d.day}T00:00:00Z`).getUTCDay()
    const last = weeks[weeks.length - 1]
    if (last === undefined || dow === 1) weeks.push([d])
    else last.push(d)
  }
  return weeks
}
