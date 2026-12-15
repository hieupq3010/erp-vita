import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  ExportSheet,
  IncomeSheet,
  MyPolicy,
  AnnouncementManageRow,
  AnnouncementReport,
  AnnouncementRow,
  MonthSheet,
  MyMonthSheet,
  DayPunches,
  MonthSummary,
  PendingPolicy,
  PeriodState,
  PolicyOverview,
  PolicyRow,
  PolicyVersion,
  PolicyVersionRow,
  RuleRow,
  RuleVersion,
  RunResult,
  SimulateEmployeeResult,
  SimulateResult,
  UnreadReport,
} from './types'

const M = 'mod_hrm_comp'
const p = (fn: string): string => methodPath(M, `hrm_comp.${fn}`)

// Bảng công
export const fetchTimesheet = (employee: string, period: string): Promise<MonthSheet> => callMethod(p('timesheet_month'), { employee, period })
export const fetchMyMonth = (period: string): Promise<MyMonthSheet> => callMethod(p('timesheet_my_month'), { period })
export const fetchDayPunches = (employee: string, day: string): Promise<DayPunches> => callMethod(p('timesheet_day_punches'), { employee, day })
export const fetchTimesheetList = (period: string): Promise<MonthSummary[]> => callMethod(p('timesheet_list'), { period })
export const fetchPeriodState = (period: string): Promise<{ period: string; state: PeriodState }> => callMethod(p('timesheet_state'), { period })
export const closePeriod = (period: string): Promise<{ state: PeriodState }> => callMethod(p('timesheet_close'), { period })
export const lockPeriod = (period: string): Promise<{ state: PeriodState }> => callMethod(p('timesheet_lock'), { period })
export const unlockPeriod = (period: string, reason: string): Promise<{ state: PeriodState }> => callMethod(p('timesheet_unlock'), { period, reason })
export const addSupplement = (employee: string, at: string, reason: string): Promise<{ employee: string }> => callMethod(p('timesheet_supplement'), { employee, at, reason })
export const exportTimesheet = (period: string): Promise<ExportSheet> => callMethod(p('timesheet_export'), { period })
export const exportTimesheetXlsx = (period: string): Promise<{ filename: string; content_base64: string; rows: number }> => callMethod(p('timesheet_export_xlsx'), { period })

// Lương thưởng
export const fetchRules = (on?: string): Promise<RuleRow[]> => callMethod(p('comp_rule_list'), on === undefined ? {} : { on })
export const simulateRun = (period: string, rows: readonly Record<string, unknown>[], companyMetrics: Record<string, string>): Promise<SimulateResult> =>
  callMethod(p('comp_simulate_run'), { period, rows: JSON.stringify(rows), company_metrics: JSON.stringify(companyMetrics) })
export const runPeriod = (period: string, rows: readonly Record<string, unknown>[], companyMetrics: Record<string, string>): Promise<RunResult> =>
  callMethod(p('comp_run'), { period, rows: JSON.stringify(rows), company_metrics: JSON.stringify(companyMetrics) })
export const closeRun = (period: string): Promise<{ closed: number }> => callMethod(p('comp_close'), { period })

export const fetchMyIncome = (period: string): Promise<IncomeSheet> => callMethod(p('comp_my_income'), { period })

// Chính sách
export const fetchPolicies = (): Promise<PolicyRow[]> => callMethod(p('policy_list'), {})
export const fetchPolicyVersion = (policy_code: string, version: number): Promise<PolicyVersion> => callMethod(p('policy_get'), { policy_code, version })
export const fetchMyPending = (): Promise<PendingPolicy[]> => callMethod(p('policy_my_pending'), {})
export const acknowledgePolicy = (policy_code: string, version: number): Promise<{ created: boolean }> => callMethod(p('policy_acknowledge'), { policy_code, version })
export const fetchUnread = (policy_code: string, version: number): Promise<UnreadReport> => callMethod(p('policy_unread_report'), { policy_code, version })

export const fetchPolicyOverview = (): Promise<PolicyOverview[]> => callMethod(p('policy_overview'), {})
export const fetchPolicyVersions = (policy_code: string): Promise<PolicyVersionRow[]> => callMethod(p('policy_versions'), { policy_code })
export const fetchMyPolicies = (): Promise<MyPolicy[]> => callMethod(p('policy_my_list'), {})
export const fetchPositionOptions = (): Promise<string[]> => callMethod(p('policy_position_options'), {})
export const createPolicyDraft = (policy_code: string, title: string, body: string, required_positions: readonly string[]): Promise<{ policy_code: string; version: number }> =>
  callMethod(p('policy_create_draft'), { policy_code, title, body, required_positions: JSON.stringify(required_positions) })
export const editPolicyDraft = (policy_code: string, version: number, title: string, body: string, required_positions: readonly string[]): Promise<{ version: number }> =>
  callMethod(p('policy_edit_draft'), { policy_code, version, title, body, required_positions: JSON.stringify(required_positions) })
export const publishPolicy = (policy_code: string, version: number): Promise<{ content_hash: string }> => callMethod(p('policy_publish'), { policy_code, version })
export const discardPolicyDraft = (policy_code: string, version: number): Promise<{ discarded: boolean }> => callMethod(p('policy_discard_draft'), { policy_code, version })

// Quy tắc lương: soạn + mô phỏng một nhân viên giả định (không ghi DB)
export const fetchRuleVersions = (): Promise<RuleVersion[]> => callMethod(p('comp_rule_versions'), {})
export const saveRule = (definition: Record<string, unknown>): Promise<{ rule_key: string }> => callMethod(p('comp_rule_save'), { definition: JSON.stringify(definition) })
export const simulateEmployee = (a: {
  period: string
  position: string
  base_salary: string
  metrics: Record<string, string>
  pit: string
  draft_rule: Record<string, unknown> | null
}): Promise<SimulateEmployeeResult> =>
  callMethod(p('comp_simulate_employee'), {
    period: a.period,
    position: a.position,
    base_salary: a.base_salary,
    metrics: JSON.stringify(a.metrics),
    pit: a.pit,
    ...(a.draft_rule === null ? {} : { draft_rule: JSON.stringify(a.draft_rule) }),
  })

// Thông báo nội bộ
export const fetchMyAnnouncements = (): Promise<AnnouncementRow[]> => callMethod(p('announcement_my_list'), {})
export const fetchManageAnnouncements = (): Promise<AnnouncementManageRow[]> => callMethod(p('announcement_manage_list'), {})
export const createAnnouncement = (title: string, content: string, requireAck: boolean, audience: string): Promise<AnnouncementRow> =>
  callMethod(p('announcement_create'), { title, content, require_ack: requireAck ? 1 : 0, audience })
export const publishAnnouncement = (name: string): Promise<AnnouncementRow> => callMethod(p('announcement_publish'), { name })
export const ackAnnouncement = (name: string): Promise<{ created: boolean }> => callMethod(p('announcement_ack'), { name })
export const fetchAnnouncementReport = (name: string): Promise<AnnouncementReport> => callMethod(p('announcement_unread_report'), { name })
