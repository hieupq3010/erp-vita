export type ReportName =
  | 'cash_book'
  | 'bank_book'
  | 'receivable'
  | 'revenue_expense'
  | 'cash_flow'
  | 'payable'
  | 'sales_invoices'
  | 'sales_summary'
  | 'stock_movement'

export type SummaryGroup = 'item' | 'day' | 'channel'

export interface ReportResult {
  title: string
  columns: string[]
  rows: string[][]
  totals: string[]
  note: string
}

