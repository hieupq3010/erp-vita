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

export interface MyMonthSheet extends MonthSheet {
  employee: string
  employee_name: string
}

export interface DayPunches {
  employee: string
  day: string
  punches: { time: string; outside: boolean }[]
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
  body_html: string
  published_at: string | null
  effective_from: string | null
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
  people: { employee: string; name: string; position: string }[]
}

export interface PolicyOverview {
  policy_code: string
  title: string
  current_version: number | null
  latest_version: number
  latest_status: PolicyStatus
  draft_version: number | null
  required_positions: string[]
  published_at: string | null
  required: number | null
  read: number | null
  percent_read: number | null
}

export interface PolicyVersionRow {
  version: number
  status: PolicyStatus
  title: string
  required_positions: string[]
  published_at: string | null
  effective_from: string | null
  content_hash: string
  required: number | null
  read: number | null
  percent_read: number | null
}

export interface MyPolicy {
  policy_code: string
  version: number
  title: string
  published_at: string | null
  effective_from: string | null
  acked: boolean
  acked_at: string | null
}

export interface RuleVersion {
  rule_key: string
  code: string
  kind: string
  effective_from: string
  metric: string
  positions: string[]
  manual: boolean
  definition: Record<string, unknown>
  metrics: string[]
  in_effect: boolean
}

export interface SimulateEmployeeResult {
  period: string
  position: string
  base_salary: string
  gross: string
  pit: string
  net: string
  held: string
  lines: IncomeLine[]
  trace: { code: string; gates_ok: boolean; failed_gates: string[]; multiplier: string; disposition: string }[]
  metrics_used: string[]
  draft_applied: boolean
}

export interface AnnouncementRow {
  name: string
  title: string
  content: string
  require_ack: boolean
  published: boolean
  audience: string
  published_at: string
  author: string
  read?: boolean
}

export interface AnnouncementManageRow extends AnnouncementRow {
  recipients: number
  read_count: number
  percent_read: number
}

export interface AnnouncementReport {
  name: string
  required: number
  read: number
  percent_read: number
  people: { employee: string; name: string; position: string }[]
}
