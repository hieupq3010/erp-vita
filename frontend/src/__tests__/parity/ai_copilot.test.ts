import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { budgetUsedPercent, isOverBudget, knownActions, toMicro } from '../../modules/ai_copilot/logic'
import { ai_copilotRoutes } from '../../modules/ai_copilot/routes'

describe('ai_copilot logic', () => {
  it('toMicro chính xác, không float', () => {
    expect(toMicro('0.000001')).toBe(1n)
    expect(toMicro('1.5')).toBe(1_500_000n)
    expect(toMicro('abc')).toBeNull()
    expect(toMicro('-1')).toBeNull()
  })

  it('vượt budget: spent >= cap, dữ liệu hỏng coi như vượt', () => {
    expect(isOverBudget('1', '1')).toBe(true)
    expect(isOverBudget('0.999999', '1')).toBe(false)
    expect(isOverBudget('x', '1')).toBe(true)
    expect(budgetUsedPercent('5', '0')).toBe(100)
    expect(budgetUsedPercent('0.5', '1')).toBe(50)
  })

  it('property: phần trăm luôn trong 0..100', () => {
    const amt = fc.integer({ min: 0, max: 1_000_000 }).map((n) => (n / 1000).toFixed(3))
    fc.assert(fc.property(amt, amt, (s, c) => {
      const p = budgetUsedPercent(s, c)
      return p >= 0 && p <= 100
    }))
  })

  it('hành động lạ bị bỏ', () => {
    expect(knownActions(['call', 'rm_rf']).map((a) => a.kind)).toEqual(['call'])
  })

  it('route gắn module', () => {
    expect(ai_copilotRoutes[0]?.meta?.module).toBe('mod_ai_copilot')
  })
})
