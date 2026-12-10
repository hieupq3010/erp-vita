import { describe, expect, it } from 'vitest'
import { EMPTY_LOCAL, adjacentColumn, applyMove, applyOrder, effectiveColumn, groupCards, revertMove, runMove, settleMove, type KanbanMoveRecord } from '../../src/design-system/kanbanLogic'

interface Card { id: string; col: string | null }
const keyOf = (c: Card): string => c.id
const colOf = (c: Card): string | null => c.col
const COLS = ['a', 'b', 'c']
const cards: Card[] = [
  { id: '1', col: 'a' },
  { id: '2', col: 'a' },
  { id: '3', col: 'b' },
  { id: 'x', col: 'zzz' },
  { id: 'n', col: null },
]
const ids = (g: Record<string, Card[]>, c: string): string[] => (g[c] ?? []).map((x) => x.id)

describe('groupCards / applyOrder', () => {
  it('chia theo cột, bỏ thẻ ở cột lạ hoặc null, cột rỗng vẫn có mảng', () => {
    const g = groupCards(cards, keyOf, colOf, COLS, EMPTY_LOCAL)
    expect(ids(g, 'a')).toEqual(['1', '2'])
    expect(ids(g, 'b')).toEqual(['3'])
    expect(g['c']).toEqual([])
  })
  it('thứ tự cục bộ ưu tiên, key chưa biết xếp sau theo thứ tự gốc', () => {
    expect(applyOrder(['1', '2', '4'], ['2', '1'])).toEqual(['2', '1', '4'])
    expect(applyOrder(['1', '2'], undefined)).toEqual(['1', '2'])
    expect(applyOrder(['1', '2'], ['9', '2'])).toEqual(['2', '1'])
  })
  it('optimistic override đổi cột hiệu lực', () => {
    expect(effectiveColumn('1', 'a', { overrides: { '1': 'c' }, order: {} })).toBe('c')
    expect(effectiveColumn('1', 'a', EMPTY_LOCAL)).toBe('a')
  })
})

const rec = (over: Partial<KanbanMoveRecord> = {}): KanbanMoveRecord => ({
  key: '1',
  from: 'a',
  to: 'b',
  fromIndex: 0,
  fromOrder: ['2'],
  toOrder: ['1', '3'],
  ...over,
})

describe('applyMove / revertMove / settleMove', () => {
  it('kéo sang cột khác: thẻ vào cột đích đúng vị trí, cột nguồn bỏ thẻ', () => {
    const g = groupCards(cards, keyOf, colOf, COLS, applyMove(EMPTY_LOCAL, rec()))
    expect(ids(g, 'a')).toEqual(['2'])
    expect(ids(g, 'b')).toEqual(['1', '3'])
  })
  it('vào cột rỗng', () => {
    const l = applyMove(EMPTY_LOCAL, rec({ to: 'c', toOrder: ['1'] }))
    expect(ids(groupCards(cards, keyOf, colOf, COLS, l), 'c')).toEqual(['1'])
  })
  it('rollback đưa thẻ về đúng cột và vị trí cũ', () => {
    const r = rec({ key: '2', fromIndex: 1, fromOrder: ['1'], toOrder: ['3', '2'] })
    const l = revertMove(applyMove(EMPTY_LOCAL, r), r)
    const g = groupCards(cards, keyOf, colOf, COLS, l)
    expect(ids(g, 'a')).toEqual(['1', '2'])
    expect(ids(g, 'b')).toEqual(['3'])
    expect(l.overrides).toEqual({})
  })
  it('rollback không đụng thẻ khác đang chờ lưu', () => {
    const first = rec({ key: '1', toOrder: ['3', '1'], fromOrder: ['2'] })
    const second = rec({ key: '2', from: 'a', to: 'c', fromIndex: 0, fromOrder: [], toOrder: ['2'] })
    let l = applyMove(EMPTY_LOCAL, first)
    l = applyMove(l, second)
    l = revertMove(l, first)
    expect(l.overrides).toEqual({ '2': 'c' })
    const g = groupCards(cards, keyOf, colOf, COLS, l)
    expect(ids(g, 'c')).toEqual(['2'])
    expect(ids(g, 'b')).toEqual(['3'])
    expect(ids(g, 'a')).toEqual(['1'])
  })
  it('kéo trong cùng cột chỉ đổi thứ tự, rollback trả thứ tự cũ', () => {
    const r = rec({ key: '2', from: 'a', to: 'a', fromIndex: 1, fromOrder: ['2', '1'], toOrder: ['2', '1'] })
    const l = applyMove(EMPTY_LOCAL, r)
    expect(l.overrides).toEqual({})
    expect(ids(groupCards(cards, keyOf, colOf, COLS, l), 'a')).toEqual(['2', '1'])
    expect(ids(groupCards(cards, keyOf, colOf, COLS, revertMove(l, r)), 'a')).toEqual(['1', '2'])
  })
  it('settle bỏ override nhưng giữ thứ tự cột', () => {
    const l = settleMove(applyMove(EMPTY_LOCAL, rec()), '1')
    expect(l.overrides).toEqual({})
    expect(l.order['b']).toEqual(['1', '3'])
    expect(settleMove(EMPTY_LOCAL, 'q')).toBe(EMPTY_LOCAL)
  })
})

describe('runMove', () => {
  it('không có trình xử lý hoặc trả undefined/true = giữ', async () => {
    expect(await runMove(undefined, 1)).toEqual({ ok: true })
    expect(await runMove(() => undefined, 1)).toEqual({ ok: true })
    expect(await runMove(async () => true, 1)).toEqual({ ok: true })
  })
  it('trả false = hoàn tác, không lỗi để báo', async () => {
    expect(await runMove(async () => false, 1)).toEqual({ ok: false, error: null })
  })
  it('server từ chối (ném lỗi) = hoàn tác, mang lỗi theo', async () => {
    const boom = new Error('ERR_PERMISSION_DENIED: không có quyền')
    expect(await runMove(() => Promise.reject(boom), 1)).toEqual({ ok: false, error: boom })
  })
  it('ném lỗi đồng bộ cũng được bắt', async () => {
    const r = await runMove(() => {
      throw new Error('x')
    }, 1)
    expect(r.ok).toBe(false)
  })
})

describe('adjacentColumn', () => {
  it('bỏ qua cột không nhận, hết cột thì null', () => {
    expect(adjacentColumn(COLS, 'a', 1, () => true)).toBe('b')
    expect(adjacentColumn(COLS, 'a', 1, (k) => k === 'c')).toBe('c')
    expect(adjacentColumn(COLS, 'c', 1, () => true)).toBeNull()
    expect(adjacentColumn(COLS, 'a', -1, () => true)).toBeNull()
    expect(adjacentColumn(COLS, 'zz', 1, () => true)).toBeNull()
  })
})
