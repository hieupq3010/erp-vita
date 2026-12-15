import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import type { Bootstrap } from '../../core/access'
import { filterParityNav, filterParityRoutes, groupParityNav, PARITY_MODULE_IDS, PARITY_NAV, parityRoutes } from '../../router/parity_routes'
import { PARITY_CATEGORIES, PARITY_KEYS } from '../../modules/admin/parity_settings'

const boot = (enabled: readonly string[]): Bootstrap => ({
  user: 't',
  modules: Object.fromEntries(enabled.map((m) => [m, true])),
  permissions: Object.fromEntries(enabled.map((m) => [m, ['read']])),
})

const routeModules = (): Set<string> => new Set(parityRoutes.map((r) => String(r.meta?.['module'])))

describe('parity_routes', () => {
  it('12 module id khớp danh sách của settings', () => {
    expect([...PARITY_MODULE_IDS]).toEqual([...PARITY_KEYS])
  })
  it('mọi route đều khai báo module parity và path nằm dưới /vita', () => {
    expect(parityRoutes.length).toBeGreaterThanOrEqual(12)
    for (const r of parityRoutes) {
      expect(r.path.startsWith('/vita/')).toBe(true)
      expect(PARITY_KEYS).toContain(String(r.meta?.['module']))
    }
    expect(routeModules()).toEqual(new Set(PARITY_KEYS))
  })
  it('path không trùng', () => {
    const paths = parityRoutes.map((r) => r.path)
    expect(new Set(paths).size).toBe(paths.length)
  })
  it('mỗi mục menu trỏ tới một route thật cùng module; mỗi route có mục menu', () => {
    const byPath = new Map(parityRoutes.map((r) => [r.path, String(r.meta?.['module'])]))
    for (const i of PARITY_NAV) expect(byPath.get(i.route)).toBe(i.module)
    const navPaths = new Set(PARITY_NAV.map((i) => i.route))
    // Route chi tiết (`/:name`) và biểu mẫu tạo (`/new`) mở từ danh sách, không có mục menu riêng.
    for (const p of byPath.keys()) if (!p.includes('/:') && !p.endsWith('/new')) expect(navPaths.has(p)).toBe(true)
  })
  it('menu thuộc 4 nhóm đúng thứ tự', () => {
    expect(groupParityNav(PARITY_NAV).map((g) => g.category)).toEqual([...PARITY_CATEGORIES])
  })
  it('lọc: chỉ module bật; null thì rỗng', () => {
    const b = boot(['mod_crm'])
    expect(new Set(filterParityRoutes(parityRoutes, b).map((r) => r.meta?.['module']))).toEqual(new Set(['mod_crm']))
    expect(filterParityNav(PARITY_NAV, b).every((i) => i.module === 'mod_crm')).toBe(true)
    expect(filterParityRoutes(parityRoutes, null)).toEqual([])
    expect(filterParityNav(PARITY_NAV, null)).toEqual([])
  })
  it('PBT: route và menu hiển thị <=> module bật', () => {
    fc.assert(
      fc.property(fc.subarray([...PARITY_KEYS]), (on) => {
        const b = boot(on)
        const mods = new Set(on)
        for (const r of filterParityRoutes(parityRoutes, b)) expect(mods.has(String(r.meta?.['module']))).toBe(true)
        for (const i of filterParityNav(PARITY_NAV, b)) expect(mods.has(i.module)).toBe(true)
        expect(filterParityRoutes(parityRoutes, b)).toHaveLength(parityRoutes.filter((r) => mods.has(String(r.meta?.['module']))).length)
      }),
      { numRuns: 100 },
    )
  })
})
