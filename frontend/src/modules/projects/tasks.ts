import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ColumnId, DeadlineRequest, ItemStatus } from './types'

const p = (fn: string): string => methodPath('mod_projects', `projects.${fn}`)

export interface TaskAction {
  id: string
  label: string
  /** Cột đích nếu là thao tác chuyển cột. */
  target: ColumnId | ''
  needs_reason: boolean
}

export interface TaskDetail {
  name: string
  title: string
  description: string
  status: ItemStatus
  project: string | null
  project_title: string | null
  assigned_by: string
  assignee: string
  co_workers: string[]
  watchers: string[]
  start_date: string | null
  due_date: string | null
  overdue: boolean
  require_review: boolean
  checklist: { text: string; done: boolean }[]
  return_reason: string
  deadline_request: DeadlineRequest | null
  recurrence: Recurrence
  recur_until: string | null
  link: { doctype: string; name: string } | null
  parent_item: string | null
  children: { name: string; title: string; status: ItemStatus; assignee: string | null; due_date: string | null }[]
  role: 'assigner' | 'assignee' | 'co_worker' | 'watcher' | 'other'
  actions: TaskAction[]
}

export type Recurrence = 'NONE' | 'DAILY' | 'WEEKLY' | 'MONTHLY'

export const RECURRENCE_LABEL: Readonly<Record<Recurrence, string>> = { NONE: 'Không lặp', DAILY: 'Hằng ngày', WEEKLY: 'Hằng tuần', MONTHLY: 'Hằng tháng' }
export const ROLE_LABEL: Readonly<Record<TaskDetail['role'], string>> = { assigner: 'Người giao', assignee: 'Người thực hiện', co_worker: 'Phối hợp', watcher: 'Theo dõi', other: 'Khác' }

export interface NewTask {
  title: string
  project: string
  assignees: string[]
  start_date: string
  due_date: string
  description: string
  checklist: string[]
  watchers: string[]
  require_review: boolean
  recurrence: Recurrence
  recur_until: string
}

/** Tách danh sách email/tên từ ô nhập: phân cách bằng dấu phẩy, chấm phẩy, khoảng trắng hoặc xuống dòng; bỏ trùng. */
export function parsePeople(text: string): string[] {
  const out: string[] = []
  for (const t of text.split(/[\s,;]+/)) {
    const v = t.trim()
    if (v !== '' && !out.includes(v)) out.push(v)
  }
  return out
}

/** Lỗi nhập ở FE (máy chủ vẫn kiểm lại). null nếu hợp lệ. */
export function taskError(t: NewTask): string | null {
  if (t.title.trim() === '') return 'Nhập tên việc.'
  if (t.start_date !== '' && t.due_date !== '' && t.due_date < t.start_date) return 'Hạn phải từ ngày bắt đầu trở đi.'
  if (t.recurrence !== 'NONE') {
    if (t.due_date === '') return 'Việc lặp cần có hạn.'
    if (t.recur_until !== '' && t.recur_until < t.due_date) return 'Ngày kết thúc lặp phải từ hạn đầu trở đi.'
  }
  return null
}

export const fetchTask = (name: string): Promise<TaskDetail> => callMethod<TaskDetail>(p('task_detail'), { name })
export const createTask = (t: NewTask): Promise<{ name: string }> =>
  callMethod<{ name: string }>(p('create_task'), { ...t, require_review: t.require_review ? 1 : 0 })
export const cancelTask = (name: string, reason: string): Promise<{ name: string }> => callMethod<{ name: string }>(p('cancel_task'), { name, reason })
export const toggleCheck = (name: string, index: number, done: boolean): Promise<{ done: number; total: number }> =>
  callMethod<{ done: number; total: number }>(p('toggle_check'), { name, index, done: done ? 1 : 0 })
export const setDue = (name: string, newDue: string): Promise<{ name: string }> => callMethod<{ name: string }>(p('set_due'), { name, new_due: newDue })
