import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  AllocationResult,
  AllocationSim,
  Briefing,
  CallOffDetail,
  ContractDetail,
  ContractList,
  ContractTerms,
  DemandQueue,
  DispatchProposal,
  LockResult,
  LotExplain,
  Overview,
  PoolBoard,
  PoolDetail,
  PoolInput,
  RuleInput,
  RulesBoard,
} from './hubTypes'

const M = 'mod_tender_moq'
const control = (fn: string): string => methodPath(M, `control.${fn}`)
const replenish = (fn: string): string => methodPath(M, `replenish.${fn}`)
const hub = (fn: string): string => methodPath(M, `hub.${fn}`)
const tower = (fn: string): string => methodPath(M, `tower.${fn}`)
const js = (v: unknown): string => JSON.stringify(v)

export interface CostSimResult {
  amount: string
  allocated_total: string
  allocations: { line: string; participant: string; amount: string }[]
}
export interface AnnexSimResult {
  effective: string
  max_allowed: string
  remaining_max: string
  usage_pct: string
}

// ---- Control tower + hợp đồng
export const loadOverview = (): Promise<Overview> => callRead<Overview>(control('overview'))
export const loadBriefing = (): Promise<Briefing> => callMethod<Briefing>(control('ai_briefing'))
export const loadContracts = (): Promise<ContractList> => callRead<ContractList>(control('contract_list'))
export const loadContract = (tender: string): Promise<ContractDetail> => callRead<ContractDetail>(control('contract_detail'), { tender })
export const extractContract = (tender: string, text: string): Promise<{ simulated: boolean; terms: ContractTerms }> => callMethod(control('ai_extract_contract'), { tender, text })
export const applyTerms = (tender: string, terms: ContractTerms): Promise<{ items_added: number; items_skipped: string[] }> => callMethod(control('apply_terms'), { tender, terms: js(terms) })
export const addDocument = (a: { tender: string; doc_type: string; title: string; ref_no: string; issued_on: string; expires_on: string; status: string }): Promise<unknown> =>
  callMethod(control('add_document'), a)
export const setDocumentStatus = (name: string, status: string): Promise<unknown> => callMethod(control('set_document_status'), { name, status })
export const recordDelivery = (a: { tender: string; call_off: string; qty: string; amount: string; invoice_no: string; due_date: string; delivered_on: string }): Promise<unknown> =>
  callMethod(control('record_delivery'), a)
export const recordPayment = (delivery: string, amount: string): Promise<unknown> => callMethod(control('record_payment'), { delivery, amount })
export const addAnnex = (tender: string, annex_no: string, delta_qty: string, note: string, signed_on: string): Promise<unknown> =>
  callMethod(tower('add_annex'), { tender, annex_no, delta_qty, note, signed_on })
export const simulateAnnex = (tender: string, delta_qty: string): Promise<AnnexSimResult> => callRead<AnnexSimResult>(tower('simulate_annex'), { tender, delta_qty })

// ---- Đơn gọi hàng
export const loadCallOff = (call_off: string): Promise<CallOffDetail> => callRead<CallOffDetail>(control('call_off_detail'), { call_off })
export const simulateAllocation = (call_off: string): Promise<AllocationSim> => callRead<AllocationSim>(control('simulate_allocation'), { call_off })
export const confirmAllocation = (call_off: string): Promise<AllocationResult> => callMethod<AllocationResult>(control('confirm_allocation'), { call_off })
export const parseDispatch = (call_off: string, text: string): Promise<{ simulated: boolean; proposal: DispatchProposal }> => callMethod(control('ai_parse_dispatch'), { call_off, text })
export const replaceLines = (call_off: string, lines: readonly { item: string; qty: string }[], dispatch_text: string, hospital_doc_ref: string, delivery_date: string): Promise<unknown> =>
  callMethod(control('replace_lines'), { call_off, lines: js(lines), dispatch_text, hospital_doc_ref, delivery_date })
export const cancelCallOff = (name: string): Promise<unknown> => callMethod(methodPath(M, 'tender_moq.cancel_call_off'), { name })
export const explainLots = (item: string, qty: string, delivery_date: string, requirement: Record<string, unknown>): Promise<LotExplain> =>
  callRead<LotExplain>(tower('explain_lots'), { item, qty, delivery_date, requirement: js(requirement) })

// ---- Bổ sung hàng
export const loadDemands = (): Promise<DemandQueue> => callRead<DemandQueue>(replenish('demand_queue'))
export const loadRules = (): Promise<RulesBoard> => callRead<RulesBoard>(replenish('rules_board'))
export const applySuggestion = (rule: string): Promise<unknown> => callMethod(replenish('apply_suggestion'), { rule })
export const saveRule = (r: RuleInput): Promise<{ name: string }> => callMethod(tower('save_rule'), { ...r })
export const runAutoReorder = (): Promise<unknown> => callMethod(replenish('run_auto_reorder'))

/** Hành động một chạm của hàng đợi: khoá `action.key` do server cấp; tham số server dựng sẵn. */
export function runOneTouch(key: string, method: string, params: Readonly<Record<string, string>>): Promise<unknown> {
  if (key === 'CONFIRM_ALLOCATION') return callMethod(control(method), { ...params })
  if (['VERIFY_STOCK', 'CREATE_PO', 'ADD_TO_POOL', 'SUBMIT_AIR', 'APPROVE_AIR'].includes(key)) return callMethod(replenish(method), { ...params })
  return Promise.reject(new Error(`Hành động không được hỗ trợ: ${key}`))
}

/** Hành động trên một dòng nhu cầu của hàng đợi Bổ sung hàng. `qty` chỉ dùng cho xác nhận tồn thực tế. */
export function runDemandAction(key: string, demand: string, qty?: string): Promise<unknown> {
  if (key === 'VERIFY_STOCK') return callMethod(replenish('verify_stock'), qty === undefined ? { demand } : { demand, actual_qty: qty })
  const method: Readonly<Record<string, string>> = { CREATE_PO: 'create_po', ADD_TO_POOL: 'add_to_pool', SUBMIT_AIR: 'submit_air', APPROVE_AIR: 'approve_air' }
  const m = method[key]
  return m === undefined ? Promise.reject(new Error(`Hành động không được hỗ trợ: ${key}`)) : callMethod(replenish(m), { demand })
}

// ---- Gom hàng MOQ
export const loadPoolBoard = (): Promise<PoolBoard> => callRead<PoolBoard>(hub('pool_board'))
export const loadPool = (pool: string): Promise<PoolDetail> => callRead<PoolDetail>(hub('pool_detail'), { pool })
export const createPool = (p: PoolInput): Promise<{ name: string }> => callMethod(hub('create_pool'), { ...p })
export const setCommitment = (pool: string, line: string, status: string): Promise<unknown> => callMethod(hub('set_commitment'), { pool, line, status })
export const addPartner = (a: { pool: string; participant: string; qty: string; fob_value: string; customer: string; weight_kg: string; volume_cbm: string; status: string }): Promise<unknown> =>
  callMethod(hub('add_partner'), a)
export const requestException = (pool: string): Promise<unknown> => callMethod(hub('request_exception'), { pool })
export const approveException = (pool: string): Promise<unknown> => callMethod(hub('approve_exception'), { pool })
export const lockAndCreatePo = (pool: string): Promise<LockResult> => callMethod<LockResult>(hub('lock_and_create_po'), { pool })
export const simulateCost = (pool: string, amount: string, method: string): Promise<CostSimResult> => callRead<CostSimResult>(tower('simulate_landed_cost'), { pool, amount, method })
export const postCost = (pool: string, cost_type: string, amount: string, method: string): Promise<unknown> => callMethod(tower('post_landed_cost'), { pool, cost_type, amount, method })
