import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { AdjustKind, Customer, InvoiceDetail, InvoiceListRow, InvoiceResult, LineInput, RenderedFile } from './types'

const p = (fn: string): string => methodPath('mod_einvoice', `einvoice.${fn}`)

export const fetchInvoices = (status?: string, q?: string): Promise<InvoiceListRow[]> => callMethod(p('list_invoices'), { ...(status ? { status } : {}), ...(q ? { q } : {}) })
export const fetchInvoice = (name: string): Promise<InvoiceDetail> => callMethod(p('get_invoice'), { name })

export const createInvoice = (a: { source_doc: string; customer: Customer; lines: readonly LineInput[]; idempotency_key: string; issue_now: boolean }): Promise<{ name: string; status: string; duplicate: boolean }> =>
  callMethod(p('create_invoice'), { source_doc: a.source_doc, customer: JSON.stringify(a.customer), lines: JSON.stringify(a.lines), idempotency_key: a.idempotency_key, issue_now: a.issue_now ? 1 : 0 })

export const issueInvoice = (name: string): Promise<InvoiceResult> => callMethod<InvoiceResult>(p('issue'), { name })

export const adjustInvoice = (a: { name: string; kind: AdjustKind; reason: string; customer: Customer; lines: readonly LineInput[]; idempotency_key: string }): Promise<InvoiceResult> =>
  callMethod<InvoiceResult>(p('adjust'), { name: a.name, kind: a.kind, reason: a.reason, customer: JSON.stringify(a.customer), lines: JSON.stringify(a.lines), idempotency_key: a.idempotency_key })

export const replaceInvoice = (a: { name: string; reason: string; customer: Customer; lines: readonly LineInput[]; idempotency_key: string }): Promise<InvoiceResult> =>
  callMethod<InvoiceResult>(p('replace'), { name: a.name, reason: a.reason, customer: JSON.stringify(a.customer), lines: JSON.stringify(a.lines), idempotency_key: a.idempotency_key })

export const cancelInvoice = (name: string, reason: string, cancel_date: string, agreement_no: string): Promise<InvoiceResult> =>
  callMethod<InvoiceResult>(p('cancel'), { name, reason, cancel_date, agreement_no })

export const resendTax = (name: string): Promise<{ name: string; tax_status: string }> => callMethod(p('resend_tax'), { name })
export const renderInvoice = (name: string, fmt: 'pdf' | 'xml'): Promise<RenderedFile> => callMethod(p('render'), { name, fmt })
