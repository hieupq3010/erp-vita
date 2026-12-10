import { describe, expect, it } from 'vitest'
import { usePromiseGate } from '../../src/design-system/usePromiseGate'

describe('usePromiseGate', () => {
  it('ask chờ answer; answer(null) = hủy', async () => {
    const g = usePromiseGate<string>()
    expect(g.isOpen.value).toBe(false)
    const p = g.ask()
    expect(g.isOpen.value).toBe(true)
    g.answer('lý do')
    expect(await p).toBe('lý do')
    expect(g.isOpen.value).toBe(false)
    const q = g.ask()
    g.answer(null)
    expect(await q).toBeNull()
  })
  it('hỏi lần mới thì lần cũ coi như hủy', async () => {
    const g = usePromiseGate<number>()
    const a = g.ask()
    const b = g.ask()
    expect(await a).toBeNull()
    g.answer(7)
    expect(await b).toBe(7)
  })
})
