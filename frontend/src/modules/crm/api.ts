import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ConvertOptions, ConvertResult, Customer360, DealBoard, LeadRow } from './types'

const p = (fn: string): string => methodPath('mod_crm', `crm.${fn}`)

export function listLeads(kind: 'tat_ca' | 'dang_mo' | 'cua_toi', search = ''): Promise<LeadRow[]> {
  return callMethod<LeadRow[]>(p('list_leads'), { kind, search })
}

export function setLeadStatus(name: string, status: string): Promise<{ name: string; status: string }> {
  return callMethod(p('set_lead_status'), { name, status })
}

export function dealBoard(pipeline: string): Promise<DealBoard> {
  return callMethod<DealBoard>(p('deal_board'), { pipeline })
}

export function moveDeal(name: string, stage: string, lostReason = '', reopen = false): Promise<{ stage: string; status: string }> {
  return callMethod(p('move_deal'), { name, stage, lost_reason: lostReason, reopen: reopen ? 1 : 0 })
}

export function customer360(customer: string): Promise<Customer360> {
  return callMethod<Customer360>(p('customer_360'), { customer })
}

/** Không ghi DB. */
export function simulateConvert(lead: string, opts: ConvertOptions): Promise<ConvertResult> {
  return callMethod<ConvertResult>(p('simulate_convert'), { lead, opts })
}

/** Idempotent: bấm hai lần không tạo trùng. */
export function convertLead(lead: string, opts: ConvertOptions): Promise<ConvertResult> {
  return callMethod<ConvertResult>(p('convert_lead'), { lead, opts })
}
