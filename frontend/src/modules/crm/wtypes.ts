import type { Sla } from './types'

export type TrashKind = 'deal' | 'lead'

export interface LeadDetail {
  lead: Record<string, string>
  conversion: { customer: string; contact: string; deal: string } | null
}

export interface DealRow {
  name: string
  title: string
  customer: string
  pipeline: string
  stage: string
  amount: string
  probability: number
  status: 'Open' | 'Won' | 'Lost'
  sales_person: string
}

export interface TenderRow {
  name: string
  tender_name: string
  status: string
  won_qty: string
  called_qty: string
}

export interface DealDetail {
  deal: Record<string, string>
  lines: { item: string; qty: string; rate: string; amount: string }[]
  reachable: string[]
  sla: Sla
  tenders: TenderRow[]
}

interface FunnelSale {
  sales_person: string
  target: string | null
  signed: string
  weighted: string
  coverage: string | null
  open_deals: number
  stalled: number
}
interface FunnelStage {
  stage: string
  advanced: number
  lost: number
  pending: number
  rate: string | null
}
interface StalledDeal {
  name: string
  title: string
  stage: string
  sales_person: string
  amount: string
  days: number
}
export interface FunnelAdvanced {
  quarter: { year: number; q: number; target: string | null; source: string }
  sales: FunnelSale[]
  conversion: { pipeline: string; stages: FunnelStage[] }[]
  win_rate: { won: number; lost: number; rate: string | null }
  stalled: { days: number; count: number; items: StalledDeal[] }
}
export interface Funnel extends Partial<FunnelAdvanced> {
  by_pipeline: Record<string, string>
  by_sales: Record<string, string>
}

export interface CustomerRow {
  name: string
  customer_name: string
  customer_type: string
  tax_id: string
  mobile_no: string
  customer_group: string
  open_deals: number
}

export interface ContactRow {
  name: string
  customer: string
  first_name: string
  phone: string
  email: string
}

export interface CustomerTabs {
  deals: DealRow[]
  contacts: ContactRow[]
  tenders: TenderRow[]
}

export interface TrashRow {
  name: string
  kind: TrashKind
  label: string
  deleted_reason: string
  deleted_by: string
  deleted_at: string
}

export interface OverdueScan {
  dry_run: boolean
  grace_days: number
  candidates: { name: string; stage: string; days_over: number }[]
  closed: string[]
}

export interface ImportResult {
  dry_run: boolean
  total: number
  ok: number
  duplicate: number
  invalid: number
  created: number
  rows: { line: number; status: 'OK' | 'DUPLICATE' | 'INVALID'; reason: string; lead_name: string }[]
}
