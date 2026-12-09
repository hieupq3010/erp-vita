export type ReportName = 'cash_book' | 'bank_book' | 'receivable' | 'revenue_expense' | 'cash_flow'

export interface ReportResult {
  title: string
  columns: string[]
  rows: string[][]
  totals: string[]
  note: string
}

export interface ExportResult {
  filename: string
  content: string
  encoding: 'utf-8' | 'base64'
}
