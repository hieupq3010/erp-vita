import { centsToString, stringToCents } from '../../core/money'
import type { Direction, ImportPreview } from './types'

/** Dung sai đối chiếu 1đ (khớp backend: allocation.TOLERANCE). */
const TOLERANCE_CENTS = 100n

export type AllocationStatus = 'UNRECONCILED' | 'PARTIAL' | 'RECONCILED'

/** ending == opening + in - out (không dùng float). Chuỗi sai định dạng -> false. */
export function balanceHolds(opening: string, totalIn: string, totalOut: string, ending: string): boolean {
  const [o, i, t, e] = [opening, totalIn, totalOut, ending].map(stringToCents)
  if (o === null || o === undefined || i === null || i === undefined || t === null || t === undefined || e === null || e === undefined) return false
  return e === o + i - t
}

export function endingFrom(opening: string, totalIn: string, totalOut: string): string | null {
  const o = stringToCents(opening)
  const i = stringToCents(totalIn)
  const t = stringToCents(totalOut)
  if (o === null || i === null || t === null) return null
  return centsToString(o + i - t)
}

export function allocationStatus(amount: string, allocated: string): AllocationStatus | null {
  const a = stringToCents(amount)
  const al = stringToCents(allocated)
  if (a === null || al === null || a <= 0n || al < 0n) return null
  if (al >= a - TOLERANCE_CENTS) return 'RECONCILED'
  return al > 0n ? 'PARTIAL' : 'UNRECONCILED'
}

/** Chênh lệch chốt ca = đếm thực tế - dự kiến (âm = thiếu quỹ). */
export function shiftVariance(expected: string, counted: string): string | null {
  const e = stringToCents(expected)
  const c = stringToCents(counted)
  if (e === null || c === null || c < 0n) return null
  return centsToString(c - e)
}

export function needsVarianceApproval(variance: string, toleranceVnd: string): boolean {
  const v = stringToCents(variance)
  const t = stringToCents(toleranceVnd)
  if (v === null || t === null) return true // sai dữ liệu: coi như cần duyệt
  return (v < 0n ? -v : v) > t
}

export function validateEntry(direction: Direction, amount: string, balance: string | null): string | null {
  const a = stringToCents(amount)
  if (a === null || a <= 0n) return 'Số tiền phải lớn hơn 0.'
  if (direction === 'OUT' && balance !== null) {
    const b = stringToCents(balance)
    if (b !== null && a > b) return 'Số tiền chi vượt số dư quỹ.'
  }
  return null
}

export function importSummary(p: ImportPreview): string {
  return `${p.ok} dòng hợp lệ, ${p.duplicates} dòng trùng, ${p.errors} dòng lỗi`
}

/** Người lập không được tự duyệt (khớp Z3 Proof 2); server vẫn là nơi quyết định. */
export function canApprove(creator: string, user: string): boolean {
  return creator !== '' && creator !== user
}

export const SHIFT_STATUS_LABEL: Readonly<Record<string, string>> = {
  OPEN: 'Đang mở ca',
  PENDING_VARIANCE: 'Chờ duyệt chênh lệch',
  CLOSED: 'Đã chốt ca',
}
