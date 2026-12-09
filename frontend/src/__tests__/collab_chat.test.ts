import { describe, expect, it } from 'vitest'
import { kindBadge, repliesOf, threadUnread, topLevel } from '../modules/collab/logic'
import type { ChatMessage, ThreadItem } from '../modules/collab/types'

const m = (seq: number, parent_seq = 0): ChatMessage => ({ name: `M${seq}`, seq, sender: 'a', body: 'x', creation: '', parent_seq, task_ref: '', replies: 0 })
const t = (unread: number): ThreadItem => ({ channel: 'C', channel_title: 'C', kind: 'CHANNEL', root_seq: 1, root_sender: 'a', root_body: 'x', replies: 1, last_seq: 2, unread, participants: [] })

describe('chat threads', () => {
  it('tách tin cấp 1 và trả lời', () => {
    const all = [m(1), m(2, 1), m(3), m(4, 1), m(5, 3)]
    expect(topLevel(all).map((x) => x.seq)).toEqual([1, 3])
    expect(repliesOf(all, 1).map((x) => x.seq)).toEqual([2, 4])
    expect(repliesOf(all, 9)).toEqual([])
  })
  it('tổng chưa đọc của threads bỏ số âm', () => {
    expect(threadUnread([t(2), t(0), t(-3), t(1)])).toBe(3)
  })
  it('badge theo loại kênh', () => {
    expect([kindBadge('DM'), kindBadge('GROUP'), kindBadge('CHANNEL')]).toEqual(['1-1', 'Nhóm', ''])
  })
})
