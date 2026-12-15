import type { ColumnId, DeadlineRequest, ItemStatus } from './types'

export type TaskTab = 'mine' | 'support' | 'assigned' | 'watch' | 'all'
export type TaskGroup = 'overdue' | 'today' | 'tomorrow' | 'week' | 'later' | 'none' | 'done'
export type TaskSort = 'due' | 'created' | 'title' | 'status'
export type TaskRole = 'assigner' | 'assignee' | 'co_worker' | 'watcher' | 'other'

export interface TaskRow {
  name: string
  title: string
  project: string | null
  status: ItemStatus
  column: ColumnId | null
  assigned_by: string
  assignee: string | null
  due_date: string | null
  role: TaskRole
  group: TaskGroup
  overdue: boolean
  days_late: number
  checklist_done: number
  checklist_total: number
  need_support: boolean
  has_extension_request: boolean
  co_workers: string[]
}

export interface MyTasks {
  tab: TaskTab
  counts: Record<TaskTab, number>
  items: TaskRow[]
  groups: Record<TaskGroup, TaskRow[]>
  columns: Record<ColumnId, TaskRow[]>
  today: string
}

export interface TaskComment {
  name: string
  text: string
  by: string
  at: string
  edited: boolean
}

export interface TaskAttachment {
  name: string
  file_name: string
  content_type: string
  size: number
  by: string
  at: string
}

export interface ChecklistItem {
  text: string
  done: boolean
}

export interface TaskDetail extends TaskRow {
  description: string
  start_date: string | null
  result_note: string
  support_note: string
  late_reason: string
  return_reason: string
  require_review: boolean
  checklist: ChecklistItem[]
  watchers: string[]
  deadline_request: DeadlineRequest | null
  reachable: ColumnId[]
  can_set_due: boolean
  can_decide_extension: boolean
  can_request_extension: boolean
  can_edit: boolean
  comments: TaskComment[]
  attachments: TaskAttachment[]
  activity: { at: string; by: string; text: string }[]
  link: { doctype: string; name: string } | null
}

export interface AttachmentIn {
  file_name: string
  content_type: string
  content_b64: string
}

export interface NewTask {
  title: string
  description: string
  assignee: string
  co_workers: string[]
  watchers: string[]
  due_date: string
  start_date: string
  checklist: string[]
  attachments: AttachmentIn[]
  link_doctype?: string
  link_name?: string
}

export interface LinkedTask {
  name: string
  title: string
  status: string
  assignee: string | null
  due_date: string | null
}

export type Frequency = 'DAILY' | 'WEEKLY' | 'MONTHLY'

export interface RecurringRow {
  name: string
  title: string
  assignee: string
  frequency: Frequency
  weekdays: string
  month_day: number
  enabled: boolean
  last_run: string | null
  checklist: string[]
  project: string
}

export interface DigestRow {
  name: string
  title: string
  due_date: string | null
}

export interface MyDigest {
  date: string
  overdue: DigestRow[]
  today: DigestRow[]
  tomorrow: DigestRow[]
  empty: boolean
  text: string
}

export interface LatestDigest {
  date: string
  overdue: number
  due_today: number
  due_tomorrow: number
  body: string
}
