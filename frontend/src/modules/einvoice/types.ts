export type InvoiceStatus = 'DRAFT' | 'ISSUED' | 'ADJUSTED' | 'REPLACED' | 'CANCELLED' | 'ERROR'
export type InvoiceAction = 'issue' | 'adjust' | 'replace' | 'cancel'

export interface InvoiceResult {
  status: InvoiceStatus
  number: string
  series: string
  error: string
}


