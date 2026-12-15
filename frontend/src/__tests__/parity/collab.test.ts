import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  agendaMinutes,
  canSend,
  channelLabel,
  conflictText,
  eventTitle,
  groupByDay,
  isOverdueDue,
  lastSeq,
  mergeMessages,
  nextActionId,
  overlaps,
  pendingActionIds,
  sortChannels,
  timeRange,
  totalUnread,
  validActionItem,
} from '../../modules/collab/logic'
import { collabRoutes } from '../../modules/collab/routes'
import type { ActionItem, CalendarEvent, Channel, ChatMessage } from '../../modules/collab/types'

const chan = (over: Partial<Channel> = {}): Channel => ({ name: 'C1', title: 'Chung', kind: 'CHANNEL', members: ['a', 'b'], unread: 0, ...over })
const msg = (seq: number, body = 'x'): ChatMessage => ({ name: `M${seq}`, seq, sender: 'a', body, creation: '', parent_seq: 0, task_ref: '', replies: 0 })
const ev = (id: string, start: string, end: string, busy = false): CalendarEvent => ({ id, title: `ev ${id}`, start, end, busy_only: busy })

describe('chat logic', () => {
  it('đếm chưa đọc và đẩy kênh có tin chưa đọc lên đầu', () => {
    const cs = [chan({ name: 'b', title: 'B' }), chan({ name: 'a', title: 'A', unread: 3 }), chan({ name: 'c', title: 'C', unread: 1 })]
    expect(totalUnread(cs)).toBe(4)
    expect(sortChannels(cs).map((c) => c.name)).toEqual(['a', 'c', 'b'])
  })

  it('kênh 1-1 hiển thị người còn lại', () => {
    expect(channelLabel(chan({ kind: 'DM', members: ['me', 'bob'] }), 'me')).toBe('bob')
    expect(channelLabel(chan({ title: 'Kho' }), 'me')).toBe('Kho')
  })

  it('merge tin: không trùng seq, tăng dần, idempotent', () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: 1, max: 50 })), fc.array(fc.integer({ min: 1, max: 50 })), (a, b) => {
        const once = mergeMessages(a.map((s) => msg(s)), b.map((s) => msg(s)))
        const twice = mergeMessages(once, b.map((s) => msg(s)))
        expect(twice).toEqual(once)
        const seqs = once.map((m) => m.seq)
        expect(new Set(seqs).size).toBe(seqs.length)
        expect([...seqs].sort((x, y) => x - y)).toEqual(seqs)
      }),
    )
    expect(lastSeq([msg(2), msg(9), msg(4)])).toBe(9)
    expect(lastSeq([])).toBe(0)
  })

  it('canSend: không trống, tối đa 4000 ký tự', () => {
    expect(canSend('  ')).toBe(false)
    expect(canSend('hi')).toBe(true)
    expect(canSend('x'.repeat(4001))).toBe(false)
  })
})

describe('meeting logic', () => {
  it('tổng phút chương trình bỏ số âm', () => {
    expect(agendaMinutes([{ title: 'a', presenter: '', minutes: 10, conclusion: '' }, { title: 'b', presenter: '', minutes: -5, conclusion: '' }])).toBe(10)
  })

  it('mã action item mới không trùng mã cũ', () => {
    const mk = (id: string): ActionItem => ({ id, text: 't', assignee: 'a', due: null })
    expect(nextActionId([])).toBe('a1')
    expect(nextActionId([mk('a2')])).toBe('a3')
    fc.assert(
      fc.property(fc.uniqueArray(fc.integer({ min: 1, max: 20 })), (ns) => {
        const items = ns.map((n) => mk(`a${n}`))
        expect(items.some((i) => i.id === nextActionId(items))).toBe(false)
      }),
    )
  })

  it('kết luận chưa có việc và quá hạn', () => {
    const items: ActionItem[] = [
      { id: 'a1', text: 'x', assignee: 'b', due: null },
      { id: 'a2', text: 'y', assignee: 'b', due: null },
    ]
    expect(pendingActionIds(items, { a1: 'WI-1' })).toEqual(['a2'])
    expect(pendingActionIds(items, { a1: '', a2: 'WI-2' })).toEqual(['a1'])
    expect(isOverdueDue('2026-12-01', '2026-12-09', false)).toBe(true)
    expect(isOverdueDue('2026-12-01', '2026-12-09', true)).toBe(false)
    expect(isOverdueDue(null, '2026-12-09', false)).toBe(false)
    expect(validActionItem({ id: 'a', text: '', assignee: 'b', due: null })).toBe(false)
  })
})

describe('calendar logic', () => {
  it('sự kiện riêng tư của người khác hiển thị Bận', () => {
    expect(eventTitle(ev('1', '2026-12-09T08:00', '2026-12-09T09:00', true))).toBe('Bận')
    expect(eventTitle(ev('1', '2026-12-09T08:00', '2026-12-09T09:00'))).toBe('ev 1')
  })

  it('gom theo ngày, sắp theo giờ', () => {
    const g = groupByDay([ev('b', '2026-12-10T09:00', '2026-12-10T10:00'), ev('a', '2026-12-09T15:00', '2026-12-09T16:00'), ev('c', '2026-12-10T08:00', '2026-12-10T08:30')])
    expect(g.map(([d]) => d)).toEqual(['2026-12-09', '2026-12-10'])
    expect(g[1]?.[1].map((e) => e.id)).toEqual(['c', 'b'])
    expect(timeRange(ev('a', '2026-12-09T15:00', '2026-12-09T16:30'))).toBe('15:00-16:30')
  })

  it('property: xung đột đối xứng, liền kề không trùng', () => {
    const t = fc.integer({ min: 0, max: 20 })
    const mk = (s: number, d: number) => ({ start: `2026-12-09T${String(s).padStart(2, '0')}:00`, end: `2026-12-09T${String(s + d).padStart(2, '0')}:00` })
    fc.assert(
      fc.property(t, fc.integer({ min: 1, max: 3 }), t, fc.integer({ min: 1, max: 3 }), (s1, d1, s2, d2) => {
        const a = mk(s1, d1)
        const b = mk(s2, d2)
        expect(overlaps(a, b)).toBe(overlaps(b, a))
      }),
    )
    expect(overlaps(ev('x', '2026-12-09T08:00', '2026-12-09T09:00'), ev('y', '2026-12-09T09:00', '2026-12-09T10:00'))).toBe(false)
  })

  it('mô tả xung đột', () => {
    expect(conflictText({ kind: 'room', resource: 'P1', other_id: 'e' })).toContain('P1')
    expect(conflictText({ kind: 'person', resource: 'bob', other_id: 'e' })).toContain('bob')
  })
})

describe('collabRoutes', () => {
  it('khai báo module và quyền', () => {
    expect(collabRoutes.length).toBe(6)
    for (const r of collabRoutes) {
      expect(r.meta?.module).toBe('mod_collab')
      expect(r.meta?.requires).toBe(r.path === '/vita/calendar/new' ? 'create' : 'read')
    }
  })
})
