import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { BookSummary, ImportPreview, ShiftCloseResult } from './types'

const M = 'mod_treasury'
const p = (fn: string): string => methodPath(M, `treasury.${fn}`)

export const fetchBook = (code: string): Promise<BookSummary> => callMethod<BookSummary>(p('book_summary'), { code })

export const simulateEntry = (book: string, direction: string, amount: string): Promise<{ ending_balance: string }> =>
  callMethod(p('simulate_entry'), { book, direction, amount })

export const recordEntry = (a: { book: string; direction: string; amount: string; kind: string; ref: string; idempotency_key: string }): Promise<{ ending_balance: string; duplicate: boolean }> =>
  callMethod(p('record_entry'), a)

export const importPreview = (kind: string, rows: readonly Record<string, string>[]): Promise<ImportPreview> =>
  callMethod(p('import_preview'), { kind, rows: JSON.stringify(rows) })

export const shiftClose = (name: string, counted_cash: string): Promise<ShiftCloseResult> =>
  callMethod(p('shift_close'), { name, counted_cash })

export const shiftApproveVariance = (name: string, reason: string): Promise<{ status: string }> =>
  callMethod(p('shift_approve_variance'), { name, reason })
