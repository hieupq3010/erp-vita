import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ReportName, ReportResult, SummaryGroup } from './types'

const p = (fn: string): string => methodPath('mod_accounting_reports', `reports.${fn}`)

export const runReport = (name: ReportName, company: string, start: string, end: string, group: SummaryGroup = 'item'): Promise<ReportResult> =>
  callMethod<ReportResult>(p('run_report'), { name, company, start, end, group })

export interface ReportFile {
  filename: string
  content: string
  encoding: 'utf-8' | 'base64'
}
/** Xuất tệp do server sinh (csv UTF-8 hoặc xlsx base64); server tự kiểm quyền `export`. */
export const exportReport = (name: ReportName, company: string, start: string, end: string, fmt: 'csv' | 'xlsx', group: SummaryGroup = 'item'): Promise<ReportFile> =>
  callMethod<ReportFile>(p('export_report'), { name, company, start, end, fmt, group })

