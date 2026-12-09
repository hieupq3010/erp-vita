import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  COLUMN_ORDER,
  canDrop,
  clampPct,
  filterItems,
  groupByColumn,
  groupByDueDate,
  needsReturnReason,
  progressTone,
  sortByUrgency,
} from '../../modules/projects/logic'
import { projectsRoutes } from '../../modules/projects/routes'
import type { ColumnId, WorkItem } from '../../modules/projects/types'

const item = (over: Partial<WorkItem> = {}): WorkItem => ({
  name: 'W1',
  title: 'Việc 1',
  project: 'P1',
  status: 'Open',
  column: 'mo',
  assigned_by: 'a',
  assignee: 'b',
  start_date: null,
  due_date: null,
  is_milestone: false,
  parent_item: null,
  progress: 0,
  overdue: false,
  phase: 'dang_lam',
  link: null,
  reachable: ['dang_lam', 'xong'],
  deadline_request: null,
  ...over,
})

describe('projects logic', () => {
  it('chỉ cho kéo vào cột server báo hợp lệ', () => {
    const it1 = item()
    expect(canDrop(it1, 'dang_lam')).toBe(true)
    expect(canDrop(it1, 'cho_duyet')).toBe(false)
    expect(canDrop(it1, 'mo')).toBe(false)
    expect(canDrop(item({ column: null, reachable: [] }), 'mo')).toBe(false)
  })

  it('property: canDrop <=> đích nằm trong reachable và khác cột hiện tại', () => {
    const col = fc.constantFrom<ColumnId>(...COLUMN_ORDER)
    fc.assert(
      fc.property(col, col, fc.uniqueArray(col), (cur, to, reach) => {
        const it1 = item({ column: cur, reachable: reach })
        expect(canDrop(it1, to)).toBe(cur !== to && reach.includes(to))
      }),
    )
  })

  it('trả lại từ Chờ duyệt về Đang làm cần lý do', () => {
    expect(needsReturnReason(item({ column: 'cho_duyet' }), 'dang_lam')).toBe(true)
    expect(needsReturnReason(item({ column: 'cho_duyet' }), 'xong')).toBe(false)
    expect(needsReturnReason(item({ column: 'mo' }), 'dang_lam')).toBe(false)
  })

  it('clampPct luôn trong 0..100', () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false }), (v) => {
        const r = clampPct(v)
        expect(r).toBeGreaterThanOrEqual(0)
        expect(r).toBeLessThanOrEqual(100)
        expect(Number.isInteger(r)).toBe(true)
      }),
    )
    expect(progressTone(100)).toBe('done')
    expect(progressTone(50)).toBe('mid')
    expect(progressTone(10)).toBe('low')
  })

  it('gom cột bỏ việc hủy và giữ đủ việc còn lại', () => {
    const items = [item({ name: 'a' }), item({ name: 'b', column: 'xong' }), item({ name: 'c', column: null, status: 'Cancelled' })]
    const g = groupByColumn(items)
    expect(g.mo.map((x) => x.name)).toEqual(['a'])
    expect(g.xong.map((x) => x.name)).toEqual(['b'])
    expect(g.mo.length + g.dang_lam.length + g.cho_duyet.length + g.xong.length).toBe(2)
  })

  it('sắp theo mức gấp: quá hạn trước, rồi hạn tăng dần, không hạn cuối', () => {
    const sorted = sortByUrgency([
      item({ name: 'none' }),
      item({ name: 'late', overdue: true, due_date: '2026-12-01' }),
      item({ name: 'later', due_date: '2026-12-20' }),
      item({ name: 'soon', due_date: '2026-12-10' }),
    ])
    expect(sorted.map((x) => x.name)).toEqual(['late', 'soon', 'later', 'none'])
  })

  it('lịch gom theo ngày hạn, bỏ việc không hạn', () => {
    const g = groupByDueDate([item({ name: 'a', due_date: '2026-12-10' }), item({ name: 'b' }), item({ name: 'c', due_date: '2026-12-09' })])
    expect(g.map(([d]) => d)).toEqual(['2026-12-09', '2026-12-10'])
  })

  it('lọc theo từ khoá và quá hạn', () => {
    const items = [item({ name: 'a', title: 'Làm báo giá' }), item({ name: 'b', title: 'Gọi khách', overdue: true })]
    expect(filterItems(items, 'báo', false).map((x) => x.name)).toEqual(['a'])
    expect(filterItems(items, '', true).map((x) => x.name)).toEqual(['b'])
  })
})

describe('projectsRoutes', () => {
  it('khai báo module và quyền', () => {
    expect(projectsRoutes.length).toBeGreaterThanOrEqual(2)
    for (const r of projectsRoutes) {
      expect(r.meta?.module).toBe('mod_projects')
      expect(r.meta?.requires).toBe(r.path === '/vita/projects/new' || r.path === '/vita/projects/task/new' ? 'create' : 'read')
      expect(typeof r.meta?.title).toBe('string')
    }
  })
})
