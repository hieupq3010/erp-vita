import { describe, expect, it } from 'vitest'
import { parsePeople, taskError, type NewTask } from '../modules/projects/tasks'

const base: NewTask = { title: 'Việc', project: '', assignees: [], start_date: '', due_date: '', description: '', checklist: [], watchers: [], require_review: true, recurrence: 'NONE', recur_until: '' }

describe('tạo việc', () => {
  it('tách người thực hiện, bỏ trùng và khoảng trắng', () => {
    expect(parsePeople(' a@x, b@x;a@x\n c@x ,, ')).toEqual(['a@x', 'b@x', 'c@x'])
    expect(parsePeople('')).toEqual([])
  })

  it('kiểm tra tên, hạn và lặp', () => {
    expect(taskError(base)).toBeNull()
    expect(taskError({ ...base, title: '  ' })).toMatch(/tên việc/i)
    expect(taskError({ ...base, start_date: '2026-12-05', due_date: '2026-12-04' })).toMatch(/Hạn/)
    expect(taskError({ ...base, recurrence: 'DAILY' })).toMatch(/cần có hạn/)
    expect(taskError({ ...base, recurrence: 'WEEKLY', due_date: '2026-12-10', recur_until: '2026-12-09' })).toMatch(/kết thúc lặp/)
    expect(taskError({ ...base, recurrence: 'WEEKLY', due_date: '2026-12-10', recur_until: '2026-12-31' })).toBeNull()
  })
})
