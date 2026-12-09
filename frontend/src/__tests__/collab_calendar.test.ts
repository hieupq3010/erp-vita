import { describe, expect, it } from 'vitest'
import { busyBars, eventsOnDay, filterEvents, isoDate, monthGrid, placeDay, rangeFor, shiftAnchor, weekDays, weekStart } from '../modules/collab/calendarGrid'
import type { CalendarEvent } from '../modules/collab/types'

const ev = (id: string, start: string, end: string, over: Partial<CalendarEvent> = {}): CalendarEvent => ({ id, title: id, start, end, busy_only: false, ...over })

describe('lưới lịch', () => {
  it('tuần bắt đầu thứ Hai', () => {
    expect(isoDate(weekStart(new Date(2026, 11, 9)))).toBe('2026-12-07') // thứ Tư 9/12/2026
    expect(isoDate(weekStart(new Date(2026, 11, 13)))).toBe('2026-12-07') // Chủ nhật
    expect(weekDays(new Date(2026, 11, 9))).toHaveLength(7)
  })

  it('lưới tháng 6x7, hàng đầu chứa ngày 1', () => {
    const g = monthGrid(new Date(2026, 11, 20))
    expect(g).toHaveLength(6)
    expect(g.every((r) => r.length === 7)).toBe(true)
    expect(g[0]?.map(isoDate)).toContain('2026-12-01')
    expect(rangeFor('month', new Date(2026, 11, 20))).toEqual({ from: '2026-11-30', to: '2027-01-10' })
  })

  it('điều hướng theo chế độ', () => {
    const a = new Date(2026, 11, 31)
    expect(isoDate(shiftAnchor('day', a, 1))).toBe('2027-01-01')
    expect(isoDate(shiftAnchor('week', a, -1))).toBe('2026-12-24')
    expect(isoDate(shiftAnchor('month', a, 1))).toBe('2027-01-01')
  })

  it('lọc loại và chỉ của tôi', () => {
    const list = [ev('a', '2026-12-09T09:00', '2026-12-09T10:00', { kind: 'MEETING', mine: true }), ev('b', '2026-12-09T09:00', '2026-12-09T10:00', { kind: 'BUSY', mine: false })]
    expect(filterEvents(list, 'BUSY', false).map((e) => e.id)).toEqual(['b'])
    expect(filterEvents(list, 'ALL', true).map((e) => e.id)).toEqual(['a'])
    expect(filterEvents(list, 'ALL', false)).toHaveLength(2)
  })

  it('sự kiện qua đêm xuất hiện ở cả hai ngày, liền kề nửa mở không chạm ngày sau', () => {
    const night = ev('n', '2026-12-09T22:00', '2026-12-10T02:00')
    const edge = ev('e', '2026-12-09T20:00', '2026-12-10T00:00')
    expect(eventsOnDay([night], '2026-12-09')).toHaveLength(1)
    expect(eventsOnDay([night], '2026-12-10')).toHaveLength(1)
    expect(eventsOnDay([edge], '2026-12-10')).toHaveLength(0)
  })

  it('sự kiện chồng giờ chia cột, không chồng thì một cột', () => {
    const p = placeDay([ev('a', '2026-12-09T09:00', '2026-12-09T10:30'), ev('b', '2026-12-09T10:00', '2026-12-09T11:00'), ev('c', '2026-12-09T13:00', '2026-12-09T14:00')], '2026-12-09')
    const by = Object.fromEntries(p.map((x) => [x.event.id, x]))
    expect(by['a']?.cols).toBe(2)
    expect(by['b']?.col).toBe(1)
    expect(by['c']?.cols).toBe(1)
    expect(by['c']?.top).toBe(13 * 60)
    expect(by['c']?.height).toBe(60)
  })

  it('qua đêm bị kẹp trong ngày', () => {
    const p = placeDay([ev('n', '2026-12-09T22:00', '2026-12-10T02:00')], '2026-12-10')
    expect(p[0]?.top).toBe(0)
    expect(p[0]?.height).toBe(120)
  })
})

describe('dải rảnh/bận', () => {
  it('tính phần trăm trong cửa sổ 07-19 và kẹp qua đêm', () => {
    const bars = busyBars([{ start: '2026-12-09T08:00:00', end: '2026-12-09T09:00:00' }, { start: '2026-12-08T22:00:00', end: '2026-12-09T07:30:00' }], '2026-12-09', 7, 19)
    expect(bars).toEqual([{ left: (60 * 100) / 720, width: (60 * 100) / 720 }, { left: 0, width: (30 * 100) / 720 }])
  })
  it('bỏ khoảng ngoài ngày', () => {
    expect(busyBars([{ start: '2026-12-10T08:00:00', end: '2026-12-10T09:00:00' }], '2026-12-09', 7, 19)).toEqual([])
  })
})
