import type { CalendarEvent } from './types'

export type CalendarMode = 'month' | 'week' | 'day'
export type KindFilter = 'ALL' | 'MEETING' | 'BUSY' | 'TASK' | 'OTHER'

export const KIND_LABEL: Readonly<Record<KindFilter, string>> = {
  ALL: 'Tất cả',
  MEETING: 'Họp',
  BUSY: 'Bận',
  TASK: 'Việc/nhắc',
  OTHER: 'Khác',
}

const pad = (n: number): string => String(n).padStart(2, '0')
export const isoDate = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
export const parseDay = (iso: string): Date => new Date(`${iso.slice(0, 10)}T00:00:00`)
export const addDays = (d: Date, n: number): Date => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)

/** Thứ Hai đầu tuần chứa ngày d (tuần Việt Nam bắt đầu thứ Hai). */
export function weekStart(d: Date): Date {
  const dow = (d.getDay() + 6) % 7
  return addDays(d, -dow)
}

/** Lưới tháng 6 hàng x 7 cột bắt đầu thứ Hai. */
export function monthGrid(anchor: Date): Date[][] {
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
  const start = weekStart(first)
  return Array.from({ length: 6 }, (_, r) => Array.from({ length: 7 }, (_, c) => addDays(start, r * 7 + c)))
}

export function weekDays(anchor: Date): Date[] {
  const s = weekStart(anchor)
  return Array.from({ length: 7 }, (_, i) => addDays(s, i))
}

/** Khoảng [from,to] cần nạp cho chế độ xem hiện tại. */
export function rangeFor(mode: CalendarMode, anchor: Date): { from: string; to: string } {
  if (mode === 'day') return { from: isoDate(anchor), to: isoDate(anchor) }
  if (mode === 'week') {
    const w = weekDays(anchor)
    return { from: isoDate(w[0] ?? anchor), to: isoDate(w[6] ?? anchor) }
  }
  const g = monthGrid(anchor)
  return { from: isoDate(g[0]?.[0] ?? anchor), to: isoDate(g[5]?.[6] ?? anchor) }
}

export function shiftAnchor(mode: CalendarMode, anchor: Date, dir: -1 | 1): Date {
  if (mode === 'day') return addDays(anchor, dir)
  if (mode === 'week') return addDays(anchor, 7 * dir)
  return new Date(anchor.getFullYear(), anchor.getMonth() + dir, 1)
}

export function filterEvents(events: readonly CalendarEvent[], kind: KindFilter, mineOnly: boolean): CalendarEvent[] {
  return events.filter((e) => (kind === 'ALL' || (e.kind ?? 'MEETING') === kind) && (!mineOnly || e.mine === true))
}

/** Sự kiện chạm ngày `day` (kể cả qua đêm: bắt đầu trước, kết thúc sau 00:00 của ngày đó). */
export function eventsOnDay(events: readonly CalendarEvent[], day: string): CalendarEvent[] {
  const next = isoDate(addDays(parseDay(day), 1))
  return events
    .filter((e) => e.start.slice(0, 10) <= day && e.end.slice(0, 16) > `${day}T00:00` && e.start.slice(0, 16) < `${next}T00:00`)
    .sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : 0))
}

interface Placed {
  event: CalendarEvent
  /** Phút từ 00:00 của ngày, kẹp trong ngày. */
  top: number
  height: number
  col: number
  cols: number
}

const minutesOf = (iso: string): number => Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16))

/** Đặt sự kiện lên cột giờ của một ngày; sự kiện chồng giờ chia cột cạnh nhau. */
export function placeDay(events: readonly CalendarEvent[], day: string): Placed[] {
  const rows = eventsOnDay(events, day).map((event) => {
    const top = event.start.slice(0, 10) < day ? 0 : minutesOf(event.start)
    const end = event.end.slice(0, 10) > day ? 24 * 60 : minutesOf(event.end)
    return { event, top, height: Math.max(20, end - top), col: 0, cols: 1 }
  })
  const groups: Placed[][] = []
  let cur: Placed[] = []
  let curEnd = -1
  for (const r of rows) {
    if (cur.length > 0 && r.top >= curEnd) {
      groups.push(cur)
      cur = []
      curEnd = -1
    }
    cur.push(r)
    curEnd = Math.max(curEnd, r.top + r.height)
  }
  if (cur.length > 0) groups.push(cur)
  for (const g of groups) {
    const ends: number[] = []
    for (const r of g) {
      let c = ends.findIndex((e) => e <= r.top)
      if (c === -1) c = ends.length
      ends[c] = r.top + r.height
      r.col = c
    }
    for (const r of g) r.cols = ends.length
  }
  return rows
}

/** Dải bận của một người trong cửa sổ giờ [fromH, toH) của ngày `day`, tính theo % chiều ngang. */
export function busyBars(spans: readonly { start: string; end: string }[], day: string, fromH: number, toH: number): { left: number; width: number }[] {
  const lo = fromH * 60
  const hi = toH * 60
  const out: { left: number; width: number }[] = []
  for (const s of spans) {
    if (s.end.slice(0, 16) <= `${day}T00:00` || s.start.slice(0, 10) > day) continue
    const a = Math.max(lo, s.start.slice(0, 10) < day ? 0 : minutesOf(s.start))
    const b = Math.min(hi, s.end.slice(0, 10) > day ? 24 * 60 : minutesOf(s.end))
    if (b > a) out.push({ left: ((a - lo) * 100) / (hi - lo), width: ((b - a) * 100) / (hi - lo) })
  }
  return out
}

const MONTHS = 'tháng'
export function periodLabel(mode: CalendarMode, anchor: Date): string {
  if (mode === 'month') return `${MONTHS} ${anchor.getMonth() + 1}, ${anchor.getFullYear()}`
  if (mode === 'day') return `${isoDate(anchor).split('-').reverse().join('/')}`
  const w = weekDays(anchor)
  const a = w[0] ?? anchor
  const b = w[6] ?? anchor
  return `${pad(a.getDate())}/${pad(a.getMonth() + 1)} – ${pad(b.getDate())}/${pad(b.getMonth() + 1)}/${b.getFullYear()}`
}
