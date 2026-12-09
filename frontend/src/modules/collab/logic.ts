import type { ActionItem, AgendaItem, CalendarEvent, Channel, ChannelKind, ChatMessage, Conflict, ThreadItem } from './types'

/** Tin cấp 1 của kênh (không phải trả lời trong luồng). */
export function topLevel(msgs: readonly ChatMessage[]): ChatMessage[] {
  return msgs.filter((m) => m.parent_seq === 0)
}

/** Trả lời của một luồng, theo seq tăng dần. */
export function repliesOf(msgs: readonly ChatMessage[], rootSeq: number): ChatMessage[] {
  return msgs.filter((m) => m.parent_seq === rootSeq)
}

/** Tổng chưa đọc của tab Threads. */
export function threadUnread(items: readonly ThreadItem[]): number {
  return items.reduce((s, t) => s + Math.max(0, t.unread), 0)
}

/** Nhãn badge: kênh 1-1 hiển thị "1-1", nhóm "Nhóm", kênh chung không nhãn. */
export function kindBadge(kind: ChannelKind): string {
  return kind === 'DM' ? '1-1' : kind === 'GROUP' ? 'Nhóm' : ''
}

export function totalUnread(channels: readonly Channel[]): number {
  return channels.reduce((s, c) => s + Math.max(0, c.unread), 0)
}

/** Kênh có tin chưa đọc lên trước, rồi theo tên. */
export function sortChannels(channels: readonly Channel[]): Channel[] {
  return [...channels].sort((a, b) => {
    if ((a.unread > 0) !== (b.unread > 0)) return a.unread > 0 ? -1 : 1
    return a.title.localeCompare(b.title, 'vi')
  })
}

/** Tên hiển thị của kênh 1-1 = người còn lại. */
export function channelLabel(c: Channel, me: string): string {
  if (c.kind !== 'DM') return c.title
  return c.members.find((m) => m !== me) ?? c.title
}

export function lastSeq(msgs: readonly ChatMessage[]): number {
  return msgs.reduce((m, x) => Math.max(m, x.seq), 0)
}

/** Gộp tin mới vào danh sách theo seq, không trùng, tăng dần (poll an toàn khi gọi lặp). */
export function mergeMessages(old: readonly ChatMessage[], incoming: readonly ChatMessage[]): ChatMessage[] {
  const m = new Map<number, ChatMessage>()
  for (const x of old) m.set(x.seq, x)
  for (const x of incoming) m.set(x.seq, x)
  return [...m.values()].sort((a, b) => a.seq - b.seq)
}

export function canSend(body: string): boolean {
  const t = body.trim()
  return t.length > 0 && t.length <= 4000
}

export function agendaMinutes(items: readonly AgendaItem[]): number {
  return items.reduce((s, i) => s + Math.max(0, i.minutes), 0)
}

export function nextActionId(items: readonly ActionItem[]): string {
  let n = items.length + 1
  const ids = new Set(items.map((i) => i.id))
  while (ids.has(`a${n}`)) n += 1
  return `a${n}`
}

export function validActionItem(a: ActionItem): boolean {
  return a.id.trim() !== '' && a.text.trim() !== '' && a.assignee.trim() !== ''
}

/** Action item chưa có việc sinh ra (đang chờ module việc bật). */
export function pendingActionIds(items: readonly ActionItem[], created: Readonly<Record<string, string>>): string[] {
  return items.filter((i) => !created[i.id]).map((i) => i.id)
}

export function isOverdueDue(due: string | null, today: string, done: boolean): boolean {
  return !done && due !== null && due < today
}

export function conflictText(c: Conflict): string {
  return c.kind === 'room' ? `Phòng ${c.resource} đã có lịch` : `${c.resource} đã có lịch khác`
}

export function eventTitle(e: CalendarEvent): string {
  return e.busy_only ? 'Bận' : e.title
}

/** Gom sự kiện theo ngày bắt đầu (YYYY-MM-DD, lấy từ chuỗi ISO), mỗi ngày sắp theo giờ. */
export function groupByDay(events: readonly CalendarEvent[]): [string, CalendarEvent[]][] {
  const m = new Map<string, CalendarEvent[]>()
  for (const e of events) {
    const day = e.start.slice(0, 10)
    const arr = m.get(day) ?? []
    arr.push(e)
    m.set(day, arr)
  }
  for (const arr of m.values()) arr.sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : 0))
  return [...m.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
}

/** Nửa mở [start,end): đối xứng, hai sự kiện liền kề không trùng. */
export function overlaps(a: Pick<CalendarEvent, 'start' | 'end'>, b: Pick<CalendarEvent, 'start' | 'end'>): boolean {
  return a.start < b.end && b.start < a.end
}

export function timeRange(e: CalendarEvent): string {
  return `${e.start.slice(11, 16)}-${e.end.slice(11, 16)}`
}
