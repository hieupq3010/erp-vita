import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ContactRow, CustomerRow, CustomerTabs, DealDetail, Funnel, ImportResult, LeadDetail, OverdueScan, TrashKind, TrashRow } from './wtypes'

const w = (fn: string): string => methodPath('mod_crm', `workspace.${fn}`)
const p = (fn: string): string => methodPath('mod_crm', `crm.${fn}`)

export function getLead(name: string): Promise<LeadDetail> {
  return callMethod<LeadDetail>(w('get_lead'), { name })
}

export function updateLead(name: string, fields: Record<string, string>): Promise<{ name: string }> {
  return callMethod(w('update_lead'), { name, fields })
}

export function createLead(fields: Record<string, string>): Promise<{ name: string; score: number }> {
  return callMethod(p('create_lead'), { fields })
}

export function getDeal(name: string): Promise<DealDetail> {
  return callMethod<DealDetail>(w('get_deal'), { name })
}

export function createDeal(title: string, customer: string, pipeline: string, lines: { item: string; qty: string; rate: string }[]): Promise<{ name: string; amount: string }> {
  return callMethod(p('create_deal'), { title, customer, pipeline, lines })
}

export function funnel(scopeAll: boolean): Promise<Funnel> {
  return callMethod<Funnel>(p('funnel'), { scope_all: scopeAll ? 1 : 0 })
}

export function listCustomers(search = ''): Promise<CustomerRow[]> {
  return callMethod<CustomerRow[]>(w('list_customers'), { search })
}

export function listContacts(search = '', customer = ''): Promise<ContactRow[]> {
  return callMethod<ContactRow[]>(w('list_contacts'), { search, customer })
}

export function customerTabs(customer: string): Promise<CustomerTabs> {
  return callMethod<CustomerTabs>(w('customer_tabs'), { customer })
}

export function softDelete(kind: TrashKind, name: string, reason: string): Promise<{ name: string }> {
  return callMethod(w('soft_delete'), { kind, name, reason })
}

export function trashList(kind: TrashKind | 'all'): Promise<TrashRow[]> {
  return callMethod<TrashRow[]>(w('trash_list'), { kind })
}

export function restoreTrash(kind: TrashKind, name: string): Promise<{ name: string }> {
  return callMethod(w('restore'), { kind, name })
}

export function purgeTrash(kind: TrashKind, name: string): Promise<{ name: string }> {
  return callMethod(w('purge'), { kind, name })
}

export function reopenDeal(name: string): Promise<{ name: string; stage: string }> {
  return callMethod(w('reopen_deal'), { name })
}

export function scanOverdueDeals(dryRun: boolean): Promise<OverdueScan> {
  return callMethod<OverdueScan>(w('scan_overdue_deals'), { dry_run: dryRun ? 1 : 0 })
}

export function importLeads(rows: Record<string, string>[], dryRun: boolean): Promise<ImportResult> {
  return callMethod<ImportResult>(w('import_leads'), { rows: JSON.stringify(rows), dry_run: dryRun ? 1 : 0 })
}
