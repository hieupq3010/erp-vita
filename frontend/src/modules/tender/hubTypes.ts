/** Kiểu dữ liệu 5 màn Thầu/MOQ (G072). Số lượng/tiền là chuỗi thập phân của server; FE không tự tính lại. */

import type { Light, LotExplain } from './towerTypes'

export type { Light, LotExplain }
export type Severity = 'critical' | 'high' | 'medium'

export interface AiState {
  module_on: boolean
  available: boolean
  reason: string
}

// ---- Dashboard
export interface QueueAction {
  key: string
  method: string
  params: Record<string, string>
  allowed: boolean
  reason: string
}
export interface QueueItem {
  key: string
  kind: 'CALL_OFF_PENDING' | 'CALL_OFF_RED' | 'DEMAND' | 'POOL_DEADLINE' | 'LOT_WATCH' | 'CONTRACT_EXPIRING'
  severity: Severity
  severity_label: string
  due_in_days: number
  title: string
  detail: string
  route: string
  action: QueueAction | null
}
export interface WatchLot {
  lot: string
  warehouse: string
  item: string
  item_name: string
  on_hand: string
  expiry: string
  state: 'BELOW_NOW' | 'SOON'
  days: number
  last_compliant: string
  tender: string
}
export interface Overview {
  server_today: string
  kpi: {
    contract: { count: number; total_value: string; called_value: string; called_pct: string }
    call_offs: { flagged: number; red: number; shortage: number; open: number }
    pools: { urgent: number; open: number; hours_min: number | null }
    lots: { soon: number; below: number; horizon_days: number }
  }
  queue: QueueItem[]
  lots: WatchLot[]
  ai: AiState
}
export interface Briefing {
  facts: string[]
  narrative: string
}

// ---- Hợp đồng
interface Quota {
  effective: string
  max_allowed: string
  remaining_base: string
  remaining_max: string
  usage_pct: string
  tolerance_used: string
}
interface ContractHead {
  name: string
  tender_name: string
  hospital: string
  contract_no: string
  bid_decision_no: string
  tender_type: string
  status: string
  start_date: string | null
  end_date: string | null
  days_left: number | null
  contract_value: string
  won_qty: string
  amended_delta: string
  tolerance_percent: string
  called_qty: string
  quota: Quota
  tone: 'success' | 'warning' | 'danger'
  min_shelf_life_months: string
  min_shelf_life_ratio: string
  require_full_compliance: boolean
  delivery_sla_days: number
  standard_label: string
  sla_label: string
  expiring_soon: boolean
}
export interface ContractListRow extends ContractHead {
  open_call_offs: number
  red_call_offs: number
}
export interface ContractList {
  rows: ContractListRow[]
  caps: { create: boolean }
}
export interface TenderItemRow {
  name: string
  item: string
  item_name: string
  category: string
  won_qty: string
  called_qty: string
  remaining: string
  unit_price: string
  value: string
  physical: string
  eligible: string
  eligible_short: boolean
}
export interface ContractCallOffRow {
  name: string
  hospital_doc_ref: string
  qty: string
  delivery_date: string | null
  status: string
  allocation_status: AllocationStatus
  sla_risk_level: Light | ''
  shortage: string
}
export interface AnnexRow {
  name: string
  annex_no: string
  delta_qty: string
  signed_on: string | null
  note: string
  by: string
}
export interface LegalDoc {
  name: string
  doc_type: string
  title: string
  ref_no: string
  issued_on: string | null
  expires_on: string | null
  status: 'VERIFIED' | 'PENDING' | 'MISSING'
  expired: boolean
}
export interface DeliveryRow {
  name: string
  call_off: string
  delivered_on: string | null
  qty: string
  amount: string
  invoice_no: string
  due_date: string | null
  paid_amount: string
  outstanding: string
  overdue_days: number
}
export interface ContractDetail extends ContractHead {
  items: TenderItemRow[]
  call_offs: ContractCallOffRow[]
  annexes: AnnexRow[]
  documents: LegalDoc[]
  deliveries: DeliveryRow[]
  debt: { delivered_qty: string; billed: string; paid: string; outstanding: string; overdue: string }
  ai: AiState
  caps: { write: boolean; create: boolean }
}
export interface ContractTerms {
  contract_no: string
  bid_decision_no: string
  start_date: string
  end_date: string
  min_shelf_life_months: string
  min_shelf_life_ratio: string
  delivery_sla_days: string
  items: { item: string; qty: string; unit_price: string; matched?: boolean }[]
}

// ---- Đơn gọi hàng
export type AllocationStatus = 'RECEIVED' | 'FULLY_ALLOCATED' | 'PARTIALLY_ALLOCATED' | 'SHORTAGE' | 'DELIVERING' | 'COMPLETED'
export interface GridRow {
  line: string
  item: string
  item_name: string
  need: string
  physical: string
  eligible: string
  excluded: string
  allocatable: string
  shortage: string
  branch: 'GREEN' | 'YELLOW' | 'RED'
  lead_light: Light
  slack_sea: number
  slack_air: number
  latest_po_sea: string
  mode: string
  default_lead_time: boolean
  tolerance_warning: boolean
}
export interface CallOffDemand {
  name: string
  item: string
  qty: string
  status: string
  light: Light
  mode: string
  po: string
  pool: string
}
export interface CallOffDetail {
  name: string
  tender: string
  tender_name: string
  hospital: string
  contract_no: string
  status: string
  allocation_status: AllocationStatus
  delivery_date: string
  received_on: string | null
  hospital_doc_ref: string
  dispatch_text: string
  qty: string
  standard_label: string
  requirement: { min_months: string; min_ratio: string; require_full_compliance: boolean }
  grid: GridRow[]
  worst: 'GREEN' | 'YELLOW' | 'RED'
  totals: { need: string; allocatable: string; shortage: string }
  demands: CallOffDemand[]
  ai: AiState
  caps: { confirm: boolean; edit_lines: boolean; cancel: boolean }
}
export interface DispatchProposal {
  doc_ref: string
  delivery_date: string
  items: { item: string; qty: string; matched?: boolean }[]
}
export interface AllocationSim {
  simulated: boolean
  allocation_status: AllocationStatus
  grid: GridRow[]
}
export interface AllocationResult {
  simulated: boolean
  name: string
  allocation_status: AllocationStatus
  reserved: string
  shortage: string
  demands: string[]
}

// ---- Bổ sung hàng
export interface DemandAction {
  key: 'VERIFY_STOCK' | 'CREATE_PO' | 'ADD_TO_POOL' | 'SUBMIT_AIR' | 'APPROVE_AIR'
  allowed: boolean
}
export interface DemandRow {
  name: string
  item: string
  item_name: string
  warehouse: string
  qty: string
  source: 'CALL_OFF_SHORTAGE' | 'MIN_MAX_TRIGGER'
  call_off: string
  tender: string
  required_date: string | null
  status: string
  warehouse_verified: boolean
  verified_qty: string | null
  light: Light
  slack_sea: number | null
  slack_air: number | null
  mode: string
  latest_po_sea: string | null
  pool: string
  po_reference: string
  moq: string
  actions: DemandAction[]
}
export interface DemandQueue {
  rows: DemandRow[]
  counts: { open: number; verified: number; air: number; call_off: number; min_max: number }
  caps: { warehouse: boolean; buyer: boolean; approver: boolean }
}
export interface Suggestion {
  min_qty: string
  max_qty: string
  mean_weekly: string
  sigma_weekly: string
  safety_stock: string
  weeks: number
  changed: boolean
}
export interface RuleRow {
  name: string
  item: string
  item_name: string
  warehouse: string
  strategy: 'MTS_MIN_MAX' | 'MTO_TENDER'
  min_qty: string
  max_qty: string
  moq_qty: string
  supplier: string
  service_level_z: string
  lead: { production: number; transit_sea: number; transit_air: number; customs_qc: number; buffer: number; default: boolean; total_sea: number; total_air: number }
  eligible: string
  forecast: string
  below_min: boolean
  required_date: string | null
  light: Light
  slack_sea: number | null
  suggestion: Suggestion | null
  suggestion_note: string
  can_write: boolean
}
export interface RulesBoard {
  rules: RuleRow[]
  candidates: { item: string; item_name: string }[]
  caps: { write: boolean }
}
export interface RuleInput {
  item: string
  warehouse: string
  strategy: string
  reorder_level: string
  max_qty: string
  lead_production: string
  lead_transit_sea: string
  lead_transit_air: string
  lead_customs_qc: string
  lead_buffer: string
  required_date: string
  moq_qty: string
  supplier: string
  service_level_z: string
}

// ---- Gom hàng MOQ
export interface Segment {
  key: 'INTERNAL_REQUIRED' | 'INTERNAL_PLANNED' | 'PARTNER' | 'SHORTFALL'
  qty: string
  pct: string
}
export interface PoolCard {
  name: string
  title: string
  pool_type: 'INTERNAL' | 'CO_PURCHASE'
  supplier: string
  item: string
  item_name: string
  status: string
  shipping_mode: string
  importer: string
  deadline: string | null
  hours_left: number | null
  urgent: boolean
  moq_qty: string
  mov_amount: string
  qty: string
  value: string
  moq_pct: string
  mov_pct: string
  moq_ok: boolean
  segments: Segment[]
  partners_confirmed: number
  partners_pending: number
  pending_qty: string
  po_reference: string
  locked: boolean
}
export interface PoolBoard {
  server_now: string
  pools: PoolCard[]
  caps: { create: boolean }
  counts: { urgent: number; moq_met: number; open: number }
}
export interface PoolLineRow {
  name: string
  participant: string
  participant_type: 'INTERNAL_DEMAND' | 'INTERNAL_PROACTIVE' | 'EXTERNAL_PARTNER'
  customer: string
  commitment_status: 'PROPOSED' | 'CONFIRMED' | 'DEPOSITED' | 'WITHDRAWN'
  item: string
  qty: string
  fob_value: string
  weight_kg: string
  volume_cbm: string
  shared_cost: string
  unit_landed_cost: string
  handover_value: string
  counted: boolean
  confirmed_by: string
  confirmed_on: string | null
}
export interface DecisionOption {
  code: 'SELF_ABSORB' | 'INTERNAL_POOL' | 'CO_PURCHASE'
  absorbed_qty: string
  m_consume: string | null
  index: string | null
  risk: 'SELF_ABSORB_TO_MOQ' | 'INTERNAL_POOL_OR_COPURCHASE' | 'COPURCHASE_OR_APPROVAL_EXCEPTION'
  available: boolean
}
export interface Decision {
  gap: string
  safe_window: string
  recommended: string
  needs_exception: boolean
  options: DecisionOption[]
}
export interface LedgerEntry {
  name: string
  cost_type: string
  amount: string
  method: string
  posted_on: string | null
  allocations: Record<string, string>
}
export interface PoolDetail extends PoolCard {
  server_now: string
  loa_holder_ref: string
  document_handover_policy: string
  monthly_demand_qty: string
  shelf_life_months: string
  unit_fob_price: string
  exception_approved: boolean
  exception_requested: boolean
  can_lock: boolean
  lock_reasons: string[]
  lines: PoolLineRow[]
  ledger: LedgerEntry[]
  decision: Decision | null
  decision_note: string
  committed_value: string
  demands: { name: string; qty: string; status: string; source: string; required_date: string | null }[]
  caps: { write: boolean; lock: boolean; approve: boolean }
}
export interface PoolInput {
  title: string
  pool_type: string
  supplier: string
  item: string
  shipping_mode: string
  importer_entity_name: string
  loa_holder_ref: string
  deadline: string
  moq_qty: string
  mov_amount: string
  monthly_demand_qty: string
  shelf_life_months: string
  unit_fob_price: string
}
export interface LockResult {
  name: string
  po: string
  locked: boolean
  existing?: boolean
  qty?: string
  amount?: string
  demands?: number
}
