import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { MODULE_IDS, can, isModuleEnabled, visibleNav, type Bootstrap } from '../../src/core/access'
import { NAV } from '../../src/core/nav'

const boot = (modules: Record<string, boolean>, perms: Record<string, string[]>): Bootstrap => ({
  user: 'u',
  modules,
  permissions: perms,
})

describe('access', () => {
  it('mod_core luôn bật', () => {
    expect(isModuleEnabled(boot({}, {}), 'mod_core')).toBe(true)
  })

  it('module tắt thì không có quyền dù ma trận cho phép', () => {
    expect(can(boot({ mod_sales: false }, { mod_sales: ['read'] }), 'mod_sales', 'read')).toBe(false)
    expect(can(boot({ mod_sales: true }, { mod_sales: ['read'] }), 'mod_sales', 'read')).toBe(true)
    expect(can(boot({ mod_sales: true }, { mod_sales: ['read'] }), 'mod_sales', 'delete')).toBe(false)
    expect(can(boot({ mod_sales: true }, {}), 'mod_sales', 'read')).toBe(false)
  })

  it('mục admin cần lock_unlock', () => {
    const b = boot({}, { mod_core: ['read'] })
    expect(visibleNav(NAV, b).map((i) => i.id)).toEqual(['home'])
    const admin = boot({}, { mod_core: ['read', 'lock_unlock'] })
    expect(visibleNav(NAV, admin).map((i) => i.id)).toEqual(['home', 'admin-modules', 'admin-rbac'])
  })

  it('property: không bao giờ hiện mục của module tắt', () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.constantFrom(...MODULE_IDS), fc.boolean()),
        fc.dictionary(fc.constantFrom(...MODULE_IDS), fc.subarray(['read', 'lock_unlock', 'create'])),
        (modules, perms) => {
          const b = boot(modules, perms)
          return visibleNav(NAV, b).every((i) => i.module === 'mod_core' || modules[i.module] === true)
        },
      ),
      { numRuns: 300 },
    )
  })

  it('property: hiện mục => can() đúng, và ngược lại', () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.constantFrom(...MODULE_IDS), fc.boolean()),
        fc.dictionary(fc.constantFrom(...MODULE_IDS), fc.subarray(['read', 'lock_unlock'])),
        (modules, perms) => {
          const b = boot(modules, perms)
          const shown = new Set(visibleNav(NAV, b).map((i) => i.id))
          return NAV.every((i) => shown.has(i.id) === can(b, i.module, i.requires ?? 'read'))
        },
      ),
      { numRuns: 300 },
    )
  })
})
