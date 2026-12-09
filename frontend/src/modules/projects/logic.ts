import type { ColumnId, WorkItem } from './types'

export const COLUMN_ORDER: readonly ColumnId[] = ['mo', 'dang_lam', 'cho_duyet', 'xong']

export const COLUMN_LABEL: Readonly<Record<ColumnId, string>> = {
  mo: 'Mở',
  dang_lam: 'Đang làm',
  cho_duyet: 'Chờ duyệt',
  xong: 'Xong',
}

/** Kéo thả chỉ qua chuyển hợp lệ do server báo (`reachable`); Cancelled không kéo. */
export function canDrop(item: WorkItem, to: ColumnId): boolean {
  return item.column !== null && item.column !== to && item.reachable.includes(to)
}

/** Về Đang làm từ Chờ duyệt (trả lại) bắt buộc lý do. */
export function needsReturnReason(item: WorkItem, to: ColumnId): boolean {
  return item.column === 'cho_duyet' && to === 'dang_lam'
}

export function clampPct(v: number): number {
  if (!Number.isFinite(v)) return 0
  return Math.max(0, Math.min(100, Math.trunc(v)))
}

export function groupByColumn(items: readonly WorkItem[]): Record<ColumnId, WorkItem[]> {
  const out: Record<ColumnId, WorkItem[]> = { mo: [], dang_lam: [], cho_duyet: [], xong: [] }
  for (const i of items) if (i.column !== null) out[i.column].push(i)
  return out
}

/** Chậm trước, rồi theo hạn tăng dần, không hạn xuống cuối. */
export function sortByUrgency(items: readonly WorkItem[]): WorkItem[] {
  return [...items].sort((a, b) => {
    if (a.overdue !== b.overdue) return a.overdue ? -1 : 1
    if (a.due_date === b.due_date) return a.name.localeCompare(b.name)
    if (a.due_date === null) return 1
    if (b.due_date === null) return -1
    return a.due_date < b.due_date ? -1 : 1
  })
}

/** Lịch: gom việc theo ngày hạn (YYYY-MM-DD); việc không hạn bị bỏ. */
export function groupByDueDate(items: readonly WorkItem[]): [string, WorkItem[]][] {
  const m = new Map<string, WorkItem[]>()
  for (const i of items) {
    if (i.due_date === null) continue
    const arr = m.get(i.due_date) ?? []
    arr.push(i)
    m.set(i.due_date, arr)
  }
  return [...m.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
}

export function filterItems(items: readonly WorkItem[], q: string, onlyOverdue: boolean): WorkItem[] {
  const needle = q.trim().toLowerCase()
  return items.filter(
    (i) =>
      (!onlyOverdue || i.overdue) &&
      (needle === '' || `${i.title} ${i.assignee ?? ''}`.toLowerCase().includes(needle)),
  )
}

export function overdueLabel(item: WorkItem): string {
  return item.overdue ? 'Quá hạn' : ''
}

export function progressTone(pct: number): 'done' | 'mid' | 'low' {
  const v = clampPct(pct)
  return v >= 100 ? 'done' : v >= 50 ? 'mid' : 'low'
}
