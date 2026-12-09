/** Kiểu dữ liệu các màn Thầu/MOQ; số lượng và tiền luôn là chuỗi Decimal từ server. */
export type Tone = 'success' | 'warning' | 'danger'
export type Light = 'GREEN' | 'YELLOW' | 'RED' | 'NONE'

export interface TowerTender {
  name: string
  tender_name: string
  customer: string
  status: string
  effective: string
  max_allowed: string
  called: string
  remaining: string
  usage_pct: string
  tone: Tone
  open_call_offs: number
  next_delivery: string | null
}

export interface DueCallOff {
  name: string
  tender: string
  qty: string
  delivery_date: string
  days: number
}

export interface MinMaxRow {
  name: string
  item: string
  warehouse: string
  strategy: string
  reorder_level: string
  max_qty: string
  eligible_on_hand: string
  forecast: string
  suggest_qty: string
  needs_mr: boolean
  required_date: string | null
  light: Light
  slack_sea: number | null
  mode: string
  latest_po: string | null
}

export interface PoolRow {
  name: string
  pool_type: string
  importer: string
  locked: boolean
  moq_qty: string
  mov_amount: string
  qty: string
  value: string
  moq_pct: string
  mov_pct: string
}

export interface Tower {
  kpi: { tenders: number; open_call_offs: number; due_soon: number; usage_critical: number; lead_red: number; pools_near_moq: number }
  tenders: TowerTender[]
  due_soon: DueCallOff[]
  lead_alerts: MinMaxRow[]
  pools: PoolRow[]
}

export interface Quota {
  effective: string
  max_allowed: string
  remaining_base: string
  remaining_max: string
  usage_pct: string
  tolerance_used: string
}

export interface ContractCallOff {
  name: string
  qty: string
  delivery_date: string
  status: string
}

export interface Annex {
  name: string
  annex_no: string
  delta_qty: string
  signed_on: string | null
  note: string
  by: string
}

export interface Contract {
  name: string
  tender_name: string
  customer: string
  status: string
  won_qty: string
  amended_delta: string
  tolerance_percent: string
  called_qty: string
  quota: Quota
  tone: Tone
  call_offs: ContractCallOff[]
  annexes: Annex[]
}

export interface AnnexSim extends Quota {
  simulated: boolean
  amended_delta: string
}

export interface CallOffRow {
  name: string
  tender: string
  tender_name: string
  qty: string
  delivery_date: string
  status: string
}

export interface Workspace {
  call_offs: CallOffRow[]
  items: string[]
}

export interface LotReason {
  code: string
  text: string
}

export interface LotRow {
  lot: string
  expiry: string
  available: string
  co_status: string
  cq_status: string
  registration_number: string
  days_at_delivery: number
  months_at_delivery: string
  life_ratio: string
  eligible: boolean
  allocated: string
  reasons: LotReason[]
}

export interface LotExplain {
  simulated: boolean
  item: string
  qty: string
  reserved_qty: string
  shortage: string
  lots: LotRow[]
  requirement: { delivery_date: string; min_months: string; min_ratio: string; require_full_compliance: boolean }
}

export interface PoolLineRow {
  name: string
  participant: string
  participant_type: string
  commitment_status: string
  item: string
  qty: string
  fob_value: string
  weight_kg: string
  volume_cbm: string
  landed_total: string
}

export interface LedgerEntry {
  name: string
  cost_type: string
  amount: string
  method: string
  posted_on: string | null
  allocations: Record<string, string>
}

export interface Basket extends PoolRow {
  can_lock: boolean
  lock_reasons: string[]
  exception_approved: boolean
  lines: PoolLineRow[]
  ledger: LedgerEntry[]
}

export interface CostSim {
  simulated: boolean
  amount: string
  method: string
  allocated_total: string
  allocations: { line: string; participant: string; amount: string }[]
}

export interface RuleInput {
  item: string
  warehouse: string
  strategy: string
  reorder_level: string
  max_qty: string
  lead_production: number
  lead_transit_sea: number
  lead_transit_air: number
  lead_customs_qc: number
  lead_buffer: number
  required_date: string
}

export interface LineInput {
  participant: string
  participant_type: string
  commitment_status: string
  item: string
  qty: string
  fob_value: string
  weight_kg: string
  volume_cbm: string
}
