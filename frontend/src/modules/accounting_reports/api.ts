import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ExportResult, ReportName, ReportResult } from './types'

const p = (fn: string): string => methodPath('mod_accounting_reports', `reports.${fn}`)

export const runReport = (name: ReportName, company: string, start: string, end: string): Promise<ReportResult> =>
  callMethod<ReportResult>(p('run_report'), { name, company, start, end })

export const exportReport = (name: ReportName, company: string, start: string, end: string, fmt: 'csv' | 'xlsx'): Promise<ExportResult> =>
  callMethod<ExportResult>(p('export_report'), { name, company, start, end, fmt })
