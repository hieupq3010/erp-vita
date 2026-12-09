import type { ColumnKey, DeadlineKind, SlaBucket } from './types'

export interface PackageFields {
  tender_name: string
  customer: string
  notice_no: string
  bid_close: string
  bid_value: string
  guarantee_amount: string
  guarantee_bank: string
}

export interface PackageTask {
  name: string
  title: string
  assignee: string | null
  due_date: string | null
  work_item: string
}

export interface PackageDetail {
  name: string
  tender_name: string
  customer: string
  status: string
  giai_doan: string
  bid_close: string | null
  handler: string
  phu_trach: string
  sales_person: string
  watchers: string[]
  task_assignees: string[]
  notice_no: string
  bid_value: string | null
  guarantee_amount: string | null
  guarantee_bank: string
  guarantee_expiry: string | null
  competitor_prices: string
  result_note: string
  restricted: boolean
  level: 'full' | 'brief'
  can_write: boolean
  column: ColumnKey | null
  deadline: { kind: DeadlineKind; text: string }
  sla: SlaBucket
  tasks: PackageTask[]
  activity: { at: string; text: string }[]
  limits: { watchers: number; tasks: number; title: number }
}

export interface TaskTemplate {
  title: string
  due_date: string
}

export interface TaskRowIn {
  title: string
  assignee: string
  due_date: string
}

export interface RelatedPackage {
  name: string
  tender_name: string
  customer: string
  status: string
  giai_doan: string
  bid_close: string | null
}
