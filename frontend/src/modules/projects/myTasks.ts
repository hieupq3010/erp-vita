import type { WorkItem } from './types'

const pad = (n: number): string => String(n).padStart(2, '0')
const isoDate = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const addDays = (d: Date, n: number): Date => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)

export type RoleTab = 'do' | 'assigned' | 'all'
export type SubFilter = 'open' | 'overdue' | 'today' | 'week' | 'review' | 'done'
export type SortKey = 'urgency' | 'due' | 'title' | 'progress'
export type ViewMode = 'list' | 'deadline'

export const ROLE_LABEL: Readonly<Record<RoleTab, string>> = { do: 'Tôi làm', assigned: 'Tôi giao', all: 'Tất cả' }
export const SUB_LABEL: Readonly<Record<SubFilter, string>> = {
  open: 'Đang mở', overdue: 'Quá hạn', today: 'Hôm nay', week: 'Tuần này', review: 'Chờ tôi duyệt', done: 'Đã xong',
}
export const SORT_LABEL: Readonly<Record<SortKey, string>> = { urgency: 'Gấp nhất', due: 'Hạn gần nhất', title: 'Tên A-Z', progress: 'Tiến độ' }

const isDone = (i: WorkItem): boolean => i.status === 'Completed' || i.status === 'Cancelled'

export function inRole(i: WorkItem, role: RoleTab, me: string): boolean {
  if (role === 'do') return i.assignee === me
  if (role === 'assigned') return i.assigned_by === me && i.assignee !== me
  return true
}

export function roleCounts(items: readonly WorkItem[], me: string): Record<RoleTab, number> {
  return { do: items.filter((i) => inRole(i, 'do', me)).length, assigned: items.filter((i) => inRole(i, 'assigned', me)).length, all: items.length }
}

export function matchesSub(i: WorkItem, f: SubFilter, me: string, today: Date): boolean {
  const day = isoDate(today)
  const weekEnd = isoDate(addDays(today, 6 - ((today.getDay() + 6) % 7)))
  switch (f) {
    case 'open': return !isDone(i)
    case 'overdue': return i.overdue
    case 'today': return !isDone(i) && i.due_date === day
    case 'week': return !isDone(i) && i.due_date !== null && i.due_date >= day && i.due_date <= weekEnd
    case 'review': return i.status === 'Pending Review' && i.assigned_by === me
    case 'done': return i.status === 'Completed'
  }
}

export function subCounts(items: readonly WorkItem[], me: string, today: Date): Record<SubFilter, number> {
  const out = { open: 0, overdue: 0, today: 0, week: 0, review: 0, done: 0 }
  for (const k of Object.keys(out) as SubFilter[]) out[k] = items.filter((i) => matchesSub(i, k, me, today)).length
  return out
}

export function sortItems(items: readonly WorkItem[], key: SortKey): WorkItem[] {
  const due = (i: WorkItem): string => i.due_date ?? '9999-12-31'
  const by: Record<SortKey, (a: WorkItem, b: WorkItem) => number> = {
    urgency: (a, b) => Number(b.overdue) - Number(a.overdue) || due(a).localeCompare(due(b)),
    due: (a, b) => due(a).localeCompare(due(b)),
    title: (a, b) => a.title.localeCompare(b.title, 'vi'),
    progress: (a, b) => b.progress - a.progress,
  }
  return [...items].sort((a, b) => by[key](a, b) || a.name.localeCompare(b.name))
}

interface DeadlineGroup {
  id: 'overdue' | 'today' | 'tomorrow' | 'week' | 'later' | 'none'
  label: string
  items: WorkItem[]
}

/** Nhóm theo hạn chót: quá hạn, hôm nay, ngày mai, trong tuần, sau đó, chưa có hạn. Bỏ nhóm rỗng. */
export function groupByDeadline(items: readonly WorkItem[], today: Date): DeadlineGroup[] {
  const d0 = isoDate(today)
  const d1 = isoDate(addDays(today, 1))
  const d7 = isoDate(addDays(today, 7))
  const g: DeadlineGroup[] = [
    { id: 'overdue', label: 'Quá hạn', items: [] }, { id: 'today', label: 'Hôm nay', items: [] }, { id: 'tomorrow', label: 'Ngày mai', items: [] },
    { id: 'week', label: 'Trong 7 ngày', items: [] }, { id: 'later', label: 'Sau đó', items: [] }, { id: 'none', label: 'Chưa có hạn', items: [] },
  ]
  for (const i of items) {
    const due = i.due_date
    const idx = due === null ? 5 : i.overdue || due < d0 ? 0 : due === d0 ? 1 : due === d1 ? 2 : due <= d7 ? 3 : 4
    g[idx]?.items.push(i)
  }
  return g.filter((x) => x.items.length > 0).map((x) => ({ ...x, items: sortItems(x.items, 'due') }))
}
