import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  activeDependents,
  cascadeDisable,
  effectiveState,
  metaOf,
  missingDeps,
  modulesByCategory,
  PARITY_CATEGORIES,
  PARITY_KEYS,
  PARITY_META,
  validateToggle,
  type Flags,
} from '../../modules/settings/parity_settings'

const CORE = ['mod_accounting', 'mod_inventory', 'mod_hrm', 'mod_tender_moq'] as const
const ALL_CORE_ON: Flags = { mod_accounting: true, mod_inventory: true, mod_hrm: true, mod_tender_moq: true }

const flagsArb = (keys: readonly string[]): fc.Arbitrary<Record<string, boolean>> =>
  fc.tuple(...keys.map(() => fc.boolean())).map((bits) => Object.fromEntries(keys.map((k, i) => [k, bits[i] === true])))

describe('parity_settings: metadata khớp registry', () => {
  it('12 module, 4 nhóm theo đúng thứ tự', () => {
    expect(PARITY_KEYS).toHaveLength(12)
    expect(modulesByCategory().map((g) => g.category)).toEqual([...PARITY_CATEGORIES])
    expect(modulesByCategory().map((g) => g.modules.length)).toEqual([3, 3, 2, 4])
  })
  it('phụ thuộc cứng và sub_features', () => {
    expect(metaOf('mod_treasury').dependsOn).toEqual(['mod_accounting'])
    expect(metaOf('mod_inventory_ops').dependsOn).toEqual(['mod_inventory'])
    expect(metaOf('mod_tender_kanban').dependsOn).toEqual(['mod_tender_moq'])
    expect(metaOf('mod_hrm_comp').dependsOn).toEqual(['mod_hrm'])
    expect(metaOf('mod_omnichannel').subFeatures.map((f) => f.key)).toEqual(['zalo', 'facebook', 'fb_ads', 'webchat', 'telephony'])
    expect(metaOf('mod_treasury').subFeatures.map((f) => f.key)).toContain('payos')
  })
  it('module lạ ném lỗi', () => {
    expect(() => metaOf('mod_x')).toThrow()
    expect(() => cascadeDisable({}, 'mod_x')).toThrow()
  })
})

describe('effectiveState', () => {
  it('mặc định tắt hết', () => {
    expect(Object.values(effectiveState({}, ALL_CORE_ON)).some(Boolean)).toBe(false)
  })
  it('bật treasury nhưng accounting tắt thì không hiệu lực', () => {
    expect(effectiveState({ mod_treasury: true }, { ...ALL_CORE_ON, mod_accounting: false })['mod_treasury']).toBe(false)
    expect(effectiveState({ mod_treasury: true }, ALL_CORE_ON)['mod_treasury']).toBe(true)
  })
  it('PBT: không có tổ hợp nào M ON mà dependency D OFF', () => {
    fc.assert(
      fc.property(flagsArb(PARITY_KEYS), flagsArb(CORE), (requested, core) => {
        const eff = effectiveState(requested, core)
        for (const m of PARITY_META) {
          if (eff[m.key] !== true) continue
          expect(requested[m.key]).toBe(true)
          for (const d of m.dependsOn) expect(d in eff ? eff[d] : core[d]).toBe(true)
        }
      }),
      { numRuns: 300 },
    )
  })
  it('PBT: tắt lõi D thì mọi module phụ thuộc D đều ẩn', () => {
    fc.assert(
      fc.property(flagsArb(PARITY_KEYS), fc.constantFrom(...CORE), (requested, dep) => {
        const eff = effectiveState(requested, { ...ALL_CORE_ON, [dep]: false })
        for (const m of PARITY_META) if (m.dependsOn.includes(dep)) expect(eff[m.key]).toBe(false)
      }),
      { numRuns: 200 },
    )
  })
  it('PBT: đơn điệu theo lõi (bật thêm lõi không làm module nào tắt đi)', () => {
    fc.assert(
      fc.property(flagsArb(PARITY_KEYS), flagsArb(CORE), (requested, core) => {
        const lo = effectiveState(requested, core)
        const hi = effectiveState(requested, { ...core, ...ALL_CORE_ON })
        for (const k of PARITY_KEYS) if (lo[k] === true) expect(hi[k]).toBe(true)
      }),
      { numRuns: 200 },
    )
  })
})

describe('validateToggle', () => {
  it('bật khi thiếu dependency: chặn và gợi ý', () => {
    const r = validateToggle({}, { ...ALL_CORE_ON, mod_accounting: false }, 'mod_einvoice', true)
    expect(r).toEqual({ ok: false, kind: 'missing_deps', modules: ['mod_accounting'] })
    expect(missingDeps({}, { ...ALL_CORE_ON, mod_accounting: false }, 'mod_einvoice')).toEqual(['mod_accounting'])
  })
  it('bật khi đủ dependency: ok; module không phụ thuộc luôn ok', () => {
    expect(validateToggle({}, ALL_CORE_ON, 'mod_einvoice', true)).toEqual({ ok: true })
    expect(validateToggle({}, {}, 'mod_crm', true)).toEqual({ ok: true })
  })
  it('tắt: ok khi không có dependent; dependents tính theo phụ thuộc trực tiếp', () => {
    expect(validateToggle({ mod_treasury: true }, ALL_CORE_ON, 'mod_treasury', false)).toEqual({ ok: true })
    expect(activeDependents({ mod_treasury: true, mod_einvoice: true }, ALL_CORE_ON, 'mod_accounting')).toEqual(['mod_einvoice', 'mod_treasury'])
    expect(() => validateToggle({}, ALL_CORE_ON, 'mod_accounting', false)).toThrow() // như registry: chỉ module parity
  })
  it('PBT: validateToggle(enable) ok <=> sau khi bật module có hiệu lực', () => {
    fc.assert(
      fc.property(flagsArb(PARITY_KEYS), flagsArb(CORE), fc.constantFrom(...PARITY_KEYS), (requested, core, mod) => {
        const ok = validateToggle(requested, core, mod, true).ok
        const eff = effectiveState({ ...requested, [mod]: true }, core)
        expect(eff[mod] === true).toBe(ok)
      }),
      { numRuns: 300 },
    )
  })
})

describe('cascadeDisable', () => {
  it('tắt module và giữ nguyên module không liên quan', () => {
    const out = cascadeDisable({ mod_crm: true, mod_treasury: true }, 'mod_treasury')
    expect(out['mod_treasury']).toBe(false)
    expect(out['mod_crm']).toBe(true)
  })
  it('PBT: sau cascade module đích tắt, mọi module khác bật có phụ thuộc parity đều không trỏ tới module tắt', () => {
    fc.assert(
      fc.property(flagsArb(PARITY_KEYS), fc.constantFrom(...PARITY_KEYS), (requested, mod) => {
        const out = cascadeDisable(requested, mod)
        expect(out[mod]).toBe(false)
        for (const m of PARITY_META) {
          if (out[m.key] !== true) continue
          for (const d of m.dependsOn) if (PARITY_KEYS.includes(d)) expect(out[d]).toBe(true)
        }
        for (const k of PARITY_KEYS) if (k !== mod && requested[k] !== true) expect(out[k]).not.toBe(true)
      }),
      { numRuns: 200 },
    )
  })
})
