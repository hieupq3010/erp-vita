export type InvoiceStatus = 'DRAFT' | 'ISSUED' | 'ADJUSTED' | 'REPLACED' | 'CANCELLED' | 'ERROR'
export type InvoiceAction = 'issue' | 'adjust' | 'replace' | 'cancel'
export type AdjustKind = 'INCREASE' | 'DECREASE' | 'INFO'
export type TaxStatus = '' | 'PENDING' | 'SENT' | 'ACCEPTED' | 'REJECTED'

export interface InvoiceResult {
  name: string
  status: InvoiceStatus
  number: string
  series: string
  error: string
  replacement?: string
  adjustment?: { kind: AdjustKind; delta: string }
}

export interface Customer {
  name: string
  tax_code: string
  address: string
  email: string
}

/** Dòng nhập liệu của form (chuỗi thập phân, không float). */
export interface LineInput {
  name: string
  qty: string
  net_rate: string
  vat_rate: string
}

interface DocLine {
  name: string
  qty: string
  unit_price: string
  net_amount: string
  vat_rate: string
  tax_amount: string
}

export interface InvoiceDocument {
  customer: Customer
  lines: DocLine[]
  net_total: string
  tax_total: string
  grand_total: string
  amount_in_words: string
  tax_code_valid: boolean
}

export interface InvoiceListRow {
  name: string
  source_doc: string
  customer_name: string
  status: InvoiceStatus
  series: string
  number: string
  grand_total: string
  issued_at: string
  invoice_kind: 'ORIGINAL' | 'REPLACEMENT'
  original_invoice_id: string
  replaced_by: string
  tax_status: TaxStatus
  adjustments: number
}

export interface InvoiceLog {
  channel: 'PROVIDER' | 'TAX_AUTHORITY'
  action: string
  from_status: string
  to_status: string
  actor: string
  tax_status: TaxStatus
  tax_ref: string
  message: string
  at: string
}

export interface InvoiceBrief {
  name: string
  series: string
  number: string
  status: InvoiceStatus
}

export interface AdjustHistoryItem {
  kind: AdjustKind
  reason: string
  before_total: string
  after_total: string
  delta: string
  at: string
  by: string
}

export interface InvoiceDetail extends InvoiceListRow {
  document: InvoiceDocument
  allowed_actions: InvoiceAction[]
  adjust_history: AdjustHistoryItem[]
  cancel: { reason: string; minutes_no: string; date: string }
  last_error: string
  tax_ref: string
  logs: InvoiceLog[]
  original: InvoiceBrief | null
  replacement: InvoiceBrief | null
  provider: string
}

export interface RenderedFile {
  filename: string
  mime: string
  content_base64: string
  size: number
}
