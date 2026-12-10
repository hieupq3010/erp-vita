import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { BookRow, BookSummary, EntryRow, ShiftCloseResult, StatementBatch, StatementCommitResult, StatementMapping, StatementMode, StatementPreview, StatementTable } from './types'

const M = 'mod_treasury'
const p = (fn: string): string => methodPath(M, `treasury.${fn}`)

export const fetchBook = (code: string): Promise<BookSummary> => callMethod<BookSummary>(p('book_summary'), { code })


export const recordEntry = (a: { book: string; direction: string; amount: string; kind: string; ref: string; idempotency_key: string }): Promise<{ ending_balance: string; duplicate: boolean }> =>
  callMethod(p('record_entry'), a)


export const shiftClose = (name: string, counted_cash: string): Promise<ShiftCloseResult> =>
  callMethod(p('shift_close'), { name, counted_cash })

export const shiftApproveVariance = (name: string, reason: string): Promise<{ status: string }> =>
  callMethod(p('shift_approve_variance'), { name, reason })

export const fetchBooks = (): Promise<BookRow[]> => callMethod(p('book_list'), {})
export const fetchEntries = (code: string, limit = 100): Promise<EntryRow[]> => callMethod(p('book_entries'), { code, limit })

// Nhập sao kê: 1) đọc tệp + gợi ý cột  2) Dry-Run  3) ghi sổ (idempotent theo hash dòng)
export const parseStatement = (filename: string, content_base64: string): Promise<StatementTable> => callMethod(p('statement_parse'), { filename, content_base64 })

interface StatementArgs {
  book: string
  rows: readonly (readonly string[])[]
  mapping: StatementMapping
  mode: StatementMode
  positiveIs: 'IN' | 'OUT'
}
const stmt = (a: StatementArgs): Record<string, unknown> => ({ book: a.book, rows: JSON.stringify(a.rows), mapping: JSON.stringify(a.mapping), mode: a.mode, positive_is: a.positiveIs })
export const previewStatement = (a: StatementArgs): Promise<StatementPreview> => callMethod(p('statement_preview'), stmt(a))
export const commitStatement = (a: StatementArgs & { fileName: string; fileHash: string }): Promise<StatementCommitResult> =>
  callMethod(p('statement_commit'), { ...stmt(a), file_name: a.fileName, file_hash: a.fileHash })
export const fetchStatementBatches = (book?: string): Promise<StatementBatch[]> => callMethod(p('statement_batches'), book === undefined ? {} : { book })
