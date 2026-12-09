import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { InvoiceResult, PayloadLineInput, PayloadPreview } from './types'

const p = (fn: string): string => methodPath('mod_einvoice', `einvoice.${fn}`)

export const simulatePayload = (lines: readonly PayloadLineInput[], grand_total: string): Promise<PayloadPreview> =>
  callMethod<PayloadPreview>(p('simulate_payload'), { lines: JSON.stringify(lines), grand_total })

export const issueInvoice = (name: string): Promise<InvoiceResult> => callMethod<InvoiceResult>(p('issue'), { name })

export const cancelInvoice = (name: string, reason: string, cancel_date: string): Promise<InvoiceResult> =>
  callMethod<InvoiceResult>(p('cancel'), { name, reason, cancel_date })

export const lookupInvoice = (name: string): Promise<{ status: string; pdf_url: string; xml_url: string }> =>
  callMethod<{ status: string; pdf_url: string; xml_url: string }>(p('lookup'), { name })
