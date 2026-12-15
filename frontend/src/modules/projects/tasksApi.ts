import { callMethod, listDocs } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ColumnId } from './types'
import type {
  AttachmentIn,
  Frequency,
  LatestDigest,
  LinkedTask,
  MyDigest,
  MyTasks,
  NewTask,
  RecurringRow,
  TaskDetail,
  TaskSort,
  TaskTab,
} from './tasksTypes'

const t = (fn: string): string => methodPath('mod_projects', `tasks.${fn}`)
const js = (v: unknown): string => JSON.stringify(v)

export const myTasks = (tab: TaskTab, q: string, sort: TaskSort, hideDone: boolean): Promise<MyTasks> =>
  callMethod<MyTasks>(t('my_tasks'), { tab, q, sort, hide_done: hideDone ? 1 : 0 })
export const taskDetail = (name: string): Promise<TaskDetail> => callMethod<TaskDetail>(t('task_detail'), { name })

export const createTask = (n: NewTask): Promise<{ name: string }> =>
  callMethod<{ name: string }>(t('create_task'), {
    title: n.title,
    description: n.description,
    assignee: n.assignee,
    co_workers: js(n.co_workers),
    watchers: js(n.watchers),
    due_date: n.due_date,
    start_date: n.start_date,
    checklist: js(n.checklist),
    attachments: js(n.attachments),
    link_doctype: n.link_doctype ?? '',
    link_name: n.link_name ?? '',
  })

export const linkedTasks = (linkDoctype: string, linkName: string): Promise<LinkedTask[]> =>
  callMethod<LinkedTask[]>(t('linked_tasks'), { link_doctype: linkDoctype, link_name: linkName })

export const moveTask = (name: string, target: ColumnId, reason = ''): Promise<unknown> => callMethod(t('move_task'), { name, target, reason })
export const toggleCheck = (name: string, index: number, done: boolean): Promise<unknown> => callMethod(t('toggle_check'), { name, index, done: done ? 1 : 0 })
export const setDue = (name: string, newDue: string): Promise<unknown> => callMethod(t('set_due'), { name, new_due: newDue })
export const requestExtension = (name: string, newDue: string, reason: string): Promise<unknown> => callMethod(t('request_extension'), { name, new_due: newDue, reason })
export const decideExtension = (name: string, approve: boolean, reason = ''): Promise<unknown> => callMethod(t('decide_extension'), { name, approve: approve ? 1 : 0, reason })
export const recordResult = (name: string, result: string): Promise<unknown> => callMethod(t('record_result'), { name, result })
export const needSupport = (name: string, needed: boolean, note = ''): Promise<unknown> => callMethod(t('need_support'), { name, needed: needed ? 1 : 0, note })
export const setLateReason = (name: string, reason: string): Promise<unknown> => callMethod(t('set_late_reason'), { name, reason })
export const addChecklistItem = (name: string, text: string): Promise<unknown> => callMethod(t('add_checklist_item'), { name, text })
export const setPeople = (name: string, assignee: string, coWorkers: string[], watchers: string[]): Promise<unknown> =>
  callMethod(t('set_people'), { name, assignee, co_workers: js(coWorkers), watchers: js(watchers) })

export const addComment = (name: string, text: string): Promise<unknown> => callMethod(t('add_comment'), { name, text })
export const editComment = (comment: string, text: string): Promise<unknown> => callMethod(t('edit_comment'), { comment, text })
export const deleteComment = (comment: string): Promise<unknown> => callMethod(t('delete_comment'), { comment })

export const addAttachment = (name: string, a: AttachmentIn): Promise<unknown> => callMethod(t('add_attachment'), { name, ...a })
export const getAttachment = (attachment: string): Promise<AttachmentIn> => callMethod<AttachmentIn>(t('get_attachment'), { attachment })
export const deleteAttachment = (attachment: string): Promise<unknown> => callMethod(t('delete_attachment'), { attachment })

interface RecurringIn {
  name: string
  title: string
  frequency: Frequency
  weekdays: string
  month_day: number
  checklist: string[]
  enabled: boolean
}
export const listRecurring = (): Promise<RecurringRow[]> => callMethod<RecurringRow[]>(t('list_recurring'), {})
export const saveRecurring = (r: RecurringIn): Promise<unknown> =>
  callMethod(t('save_recurring'), {
    name: r.name,
    title: r.title,
    frequency: r.frequency,
    weekdays: r.weekdays,
    month_day: r.month_day,
    checklist: js(r.checklist),
    enabled: r.enabled ? 1 : 0,
  })
export const deleteRecurring = (name: string): Promise<unknown> => callMethod(t('delete_recurring'), { name })

export const myDigest = (): Promise<MyDigest> => callMethod<MyDigest>(t('my_digest'), {})
export const latestDigest = (): Promise<LatestDigest | null> => callMethod<LatestDigest | null>(t('latest_digest'), {})

/** Danh sách người dùng để chọn người làm/theo dõi: đọc qua REST, không có quyền thì trả rỗng. */
export async function loadUsers(): Promise<string[]> {
  try {
    const rows = await listDocs<{ name: string }>('User', {}, { fields: ['name'], limit: 200 })
    return rows.map((r) => r.name).filter((n) => n !== 'Guest')
  } catch {
    return []
  }
}
