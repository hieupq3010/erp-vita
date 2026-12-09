import { describe, expect, it } from 'vitest'
import { groupByDeadline, inRole, matchesSub, roleCounts, sortItems, subCounts } from '../modules/projects/myTasks'
import type { WorkItem } from '../modules/projects/types'

const ME = 'me@x'
const TODAY = new Date(2026, 11, 9) // thứ Tư
const mk = (name: string, over: Partial<WorkItem> = {}): WorkItem => ({
  name, title: name, project: null, status: 'Open', column: 'mo', assigned_by: 'boss@x', assignee: ME, start_date: null, due_date: null,
  is_milestone: false, parent_item: null, progress: 0, overdue: false, phase: '', link: null, reachable: [], deadline_request: null, ...over,
})

describe('việc của tôi', () => {
  it('vai trò: tôi làm, tôi giao (không tự giao), tất cả', () => {
    const items = [mk('a'), mk('b', { assignee: 'x@x', assigned_by: ME }), mk('c', { assignee: ME, assigned_by: ME })]
    expect(inRole(items[1]!, 'assigned', ME)).toBe(true)
    expect(roleCounts(items, ME)).toEqual({ do: 2, assigned: 1, all: 3 })
  })

  it('lọc phụ: hôm nay, tuần này, chờ tôi duyệt, đã xong', () => {
    const items = [
      mk('today', { due_date: '2026-12-09' }), mk('sun', { due_date: '2026-12-13' }), mk('next', { due_date: '2026-12-14' }),
      mk('rv', { status: 'Pending Review', assigned_by: ME, assignee: 'x@x' }), mk('ok', { status: 'Completed', due_date: '2026-12-09' }),
      mk('late', { overdue: true, due_date: '2026-12-01' }),
    ]
    const c = subCounts(items, ME, TODAY)
    expect(c.today).toBe(1)
    expect(c.week).toBe(2) // hôm nay và Chủ nhật 13/12; việc đã xong không tính
    expect(c.review).toBe(1)
    expect(c.done).toBe(1)
    expect(c.overdue).toBe(1)
    expect(matchesSub(items[2]!, 'week', ME, TODAY)).toBe(false)
  })

  it('sắp xếp: gấp nhất đưa quá hạn lên, không hạn xuống cuối', () => {
    const items = [mk('n'), mk('d2', { due_date: '2026-12-20' }), mk('late', { overdue: true, due_date: '2026-12-02' }), mk('d1', { due_date: '2026-12-10' })]
    expect(sortItems(items, 'urgency').map((x) => x.name)).toEqual(['late', 'd1', 'd2', 'n'])
    expect(sortItems(items, 'progress')).toHaveLength(4)
  })

  it('nhóm theo hạn chót, bỏ nhóm rỗng', () => {
    const items = [
      mk('late', { overdue: true, due_date: '2026-12-01' }), mk('t', { due_date: '2026-12-09' }), mk('tm', { due_date: '2026-12-10' }),
      mk('w', { due_date: '2026-12-16' }), mk('l', { due_date: '2027-02-01' }), mk('n'),
    ]
    expect(groupByDeadline(items, TODAY).map((g) => [g.id, g.items.length])).toEqual([['overdue', 1], ['today', 1], ['tomorrow', 1], ['week', 1], ['later', 1], ['none', 1]])
    expect(groupByDeadline([mk('t', { due_date: '2026-12-09' })], TODAY).map((g) => g.id)).toEqual(['today'])
  })
})
