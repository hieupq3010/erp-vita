import { describe, expect, it } from 'vitest'
import { projectsRoutes } from '../../modules/projects/routes'
import {
  attachmentError,
  canDragTask,
  formatSize,
  groupTone,
  isColumn,
  needsReason,
  parseList,
  recurrenceText,
  sumDigest,
  toggleWeekday,
  weekdayNames,
} from '../../modules/projects/tasksLogic'
import type { TaskRow } from '../../modules/projects/tasksTypes'

const row = (over: Partial<TaskRow> = {}): TaskRow => ({
  name: 'W1',
  title: 'Việc',
  project: null,
  status: 'Open',
  column: 'mo',
  assigned_by: 'a@x',
  assignee: 'b@x',
  due_date: null,
  role: 'assignee',
  group: 'none',
  overdue: false,
  days_late: 0,
  checklist_done: 0,
  checklist_total: 0,
  need_support: false,
  has_extension_request: false,
  co_workers: [],
  ...over,
})

describe('tasksLogic', () => {
  it('chỉ người làm/hỗ trợ/giao mới kéo được', () => {
    expect(canDragTask(row())).toBe(true)
    expect(canDragTask(row({ role: 'watcher' }))).toBe(false)
    expect(canDragTask(row({ column: null }))).toBe(false)
  })

  it('trả việc từ Chờ duyệt về Đang làm cần lý do', () => {
    expect(needsReason('cho_duyet', 'dang_lam')).toBe(true)
    expect(needsReason('mo', 'dang_lam')).toBe(false)
    expect(needsReason('cho_duyet', 'xong')).toBe(false)
    expect(isColumn('xong')).toBe(true)
    expect(isColumn('khac')).toBe(false)
  })

  it('parseList bỏ trống và trùng', () => {
    expect(parseList('a@x, b@x;a@x\n ,c@x')).toEqual(['a@x', 'b@x', 'c@x'])
  })

  it('kiểm tra đính kèm khớp luật server', () => {
    expect(attachmentError({ name: 'a.pdf', type: 'application/pdf', size: 10 }, 0)).toBeNull()
    expect(attachmentError({ name: 'a.exe', type: 'application/x-msdownload', size: 10 }, 0)).toContain('không được hỗ trợ')
    expect(attachmentError({ name: 'a.pdf', type: 'application/pdf', size: 6 * 1024 * 1024 }, 0)).toContain('5 MB')
    expect(attachmentError({ name: 'a.pdf', type: 'application/pdf', size: 10 }, 10)).toContain('Tối đa')
  })

  it('định dạng kích thước và lịch lặp', () => {
    expect(formatSize(512)).toBe('512 B')
    expect(formatSize(2048)).toBe('2.0 KB')
    expect(weekdayNames('0,4')).toEqual(['T2', 'T6'])
    expect(recurrenceText('WEEKLY', '0,2', 0)).toBe('Hằng tuần: T2, T4')
    expect(recurrenceText('MONTHLY', '', 31)).toBe('Hằng tháng: ngày 31')
    expect(recurrenceText('DAILY', '', 0)).toBe('Hằng ngày')
    expect(toggleWeekday('0,2', 2)).toBe('0')
    expect(toggleWeekday('0', 4)).toBe('0,4')
  })

  it('tông màu theo nhóm hạn và đếm bản tin', () => {
    expect(groupTone('overdue')).toBe('danger')
    expect(groupTone('today')).toBe('warning')
    expect(groupTone('later')).toBe('neutral')
    expect(sumDigest({ overdue: [1], today: [1, 2], tomorrow: [] })).toBe(3)
  })

  it('đăng ký đủ route phân hệ Việc cá nhân', () => {
    const paths = projectsRoutes.map((r) => r.path)
    for (const p of ['/vita/projects/my', '/vita/projects/new', '/vita/projects/task/:name', '/vita/projects/recurring', '/vita/projects/digest']) expect(paths).toContain(p)
  })
})
