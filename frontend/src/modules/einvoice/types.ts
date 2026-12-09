export type InvoiceStatus = 'DRAFT' | 'ISSUED' | 'ADJUSTED' | 'REPLACED' | 'CANCELLED' | 'ERROR'
export type InvoiceAction = 'issue' | 'adjust' | 'replace' | 'cancel'

export interface InvoiceResult {
  status: InvoiceStatus
  number: string
  series: string
  error: string
}

export interface PayloadLineInput {
  name: string
  qty: string
  net_rate: string
  vat_rate: string
  is_shipping: boolean
}

export interface PayloadPreview {
  net_total: string
  tax_total: string
  grand_total: string
  amount_in_words: string
  lines: { name: string; net_amount: string; tax_amount: string; vat_rate: string }[]
}
