export type ColumnId = 'mo' | 'dang_lam' | 'cho_duyet' | 'xong'
export type ItemStatus = 'Open' | 'Working' | 'Pending Review' | 'Completed' | 'Cancelled'

export interface DeadlineRequest {
  new_due: string
  reason: string
  by: string
}

export interface WorkItem {
  name: string
  title: string
  project: string | null
  status: ItemStatus
  column: ColumnId | null
  assigned_by: string | null
  assignee: string | null
  start_date: string | null
  due_date: string | null
  is_milestone: boolean
  parent_item: string | null
  /** 0..100, server tự tính từ checklist/việc con. */
  progress: number
  overdue: boolean
  phase: string
  link: { doctype: string; name: string } | null
  /** Cột đích hợp lệ do server tính: FE chỉ cho kéo vào đây. */
  reachable: ColumnId[]
  deadline_request: DeadlineRequest | null
}

export interface Board {
  columns: Record<ColumnId, WorkItem[]>
  items: WorkItem[]
  cancelled: WorkItem[]
}

export interface ProjectRow {
  name: string
  title: string
  manager: string
  status: string
  due_date: string | null
  progress: number
}

export interface Counters {
  open: number
  overdue: number
  due_today: number
  waiting_my_review: number
}

export interface MoveResult {
  name: string
  status: ItemStatus
  action: string
}
