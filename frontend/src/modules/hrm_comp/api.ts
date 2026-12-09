import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  ExportSheet,
  IncomeSheet,
  MonthSheet,
  MonthSummary,
  PendingPolicy,
  PeriodState,
  PolicyRow,
  PolicyVersion,
  RuleRow,
  RunResult,
  SimulateResult,
  UnreadReport,
} from './types'

const M = 'mod_hrm_comp'
const p = (fn: string): string => methodPath(M, `hrm_comp.${fn}`)

// Bảng công
export const fetchTimesheet = (employee: string, period: string): Promise<MonthSheet> => callMethod(p('timesheet_month'), { employee, period })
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
