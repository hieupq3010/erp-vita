export interface BookSummary {
  code: string
  opening_balance: string
  total_in: string
  total_out: string
  ending_balance: string
}

export type Direction = 'IN' | 'OUT'


export interface ImportRowPreview {
  line: number
  status: 'OK' | 'ERROR' | 'DUPLICATE'
  errors: string[]
  key: string
}

export interface ImportPreview {
  ok: number
  errors: number
  duplicates: number
  rows: ImportRowPreview[]
}

export type ShiftStatus = 'OPEN' | 'PENDING_VARIANCE' | 'CLOSED'

export interface ShiftCloseResult {
  status: ShiftStatus
  variance: string
}

export interface BookRow {
  code: string
  kind: string
  branch: string
  ending_balance: string
  entries: number
  allow_negative: boolean
}

export interface EntryRow {
  id: string
  direction: Direction
  amount: string
  kind: string
  ref: string
  description: string
  posting_date: string
  voided: boolean
  import_batch: string
}

export type StatementMode = 'SPLIT' | 'SIGNED'
export type StatementField = 'date' | 'description' | 'reference' | 'debit' | 'credit' | 'amount' | 'balance'
export type StatementMapping = Record<StatementField, number | null>

export interface StatementTable {
  filename: string
  file_hash: string
  headers: string[]
  rows: string[][]
  header_row: number
  suggested_mapping: StatementMapping
  suggested_mode: StatementMode
  row_count: number
}

export type LineStatus = 'OK' | 'ERROR' | 'DUPLICATE'

export interface StatementLine {
  line: number
  status: LineStatus
  date: string
  direction: Direction | ''
  amount: string
  description: string
  reference: string
  key: string
  errors: string[]
  warnings: string[]
}

export interface StatementPreview {
  ok: number
  errors: number
  duplicates: number
  total_in: string
  total_out: string
  date_from: string | null
  date_to: string | null
  lines: StatementLine[]
  opening_balance: string
  closing_balance: string
  insufficient_funds: boolean
}

export interface StatementCommitResult {
  batch: string
  written: number
  skipped_duplicates: number
  errors: number
  total_in: string
  total_out: string
  opening_balance: string
  ending_balance: string
}

export interface StatementBatch {
  name: string
  book: string
  file_name: string
  rows_written: number
  rows_duplicate: number
  rows_error: number
  total_in: string
  total_out: string
  closing_balance: string
  imported_by: string
  imported_at: string
}
