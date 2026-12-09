export interface BookSummary {
  code: string
  opening_balance: string
  total_in: string
  total_out: string
  ending_balance: string
}

export type Direction = 'IN' | 'OUT'

export interface EntryForm {
  book: string
  direction: Direction
  amount: string
  kind: string
  ref: string
}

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
