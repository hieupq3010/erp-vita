export type PeriodState = 'OPEN' | 'CLOSED' | 'LOCKED'

export interface DayCell {
  day: string
  status: string
  counted: string
  cong_phep: string
  gio_lam: string
  phut_muon: number
  phut_som: number
  can_giai_trinh: boolean
  outside: boolean
}

export interface MonthSummary {
  employee: string
  standard: string
  cong_lam: string
  cong_tac: string
  cong_le: string
  cong_phep: string
  tong_cong: string
  lan_muon: number
  lan_som: number
  phut_muon: number
  phut_som: number
  vang: number
  thieu_cham: number
  can_giai_trinh: number
  gio_lam: string
  days?: DayCell[]
}

export interface MonthSheet {
  state: PeriodState
  summary: MonthSummary
  frozen: boolean
}

export interface ExportSheet {
  header: string[]
  rows: string[][]
  total_row: string[]
  weekend_columns: number[]
  signatures: string[]
  landscape: boolean
  state: PeriodState
}

export interface RuleRow {
  code: string
  kind: string
  effective_from: string
  metric: string
  positions: string[]
  manual: boolean
}

export interface IncomeLine {
  code: string
  paid: string
  held: string
  manual: boolean
}

export interface IncomeSheet {
  employee: string
  gross: string
  net: string
  held: string
  lines: IncomeLine[]
}

export interface RunTotals {
  gross: string
  pit: string
  net: string
  held: string
  employees: number
}

export interface SimulateResult {
  period: string
  totals: RunTotals
  sheets: IncomeSheet[]
}

export interface RunResult {
  period: string
  created: string[]
  recomputed: string[]
  skipped_closed: string[]
}

export type PolicyStatus = 'DRAFT' | 'PUBLISHED' | 'RETIRED'

export interface PolicyRow {
  policy_code: string
  title: string
  current_version: number | null
}

export interface PolicyVersion {
  policy_code: string
  version: number
  title: string
  body: string
  required_positions: string[]
  status: PolicyStatus
  content_hash: string
  intact: boolean
}

export interface PendingPolicy {
  policy_code: string
  version: number
  title: string
}

export interface UnreadReport {
  policy_code: string
  version: number
  required: number
  read: number
  percent_read: number
  unread: string[]
  by_position: Record<string, number>
}
