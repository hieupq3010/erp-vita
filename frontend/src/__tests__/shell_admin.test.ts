import { describe, expect, it } from 'vitest'
import { applyMenuConfig } from '../core/apps'
import { fromGrants, hasScope, isSensitive, moduleGrantCount, sameGrants, toGrants, toggleScope } from '../modules/admin/rbacLogic'

const GROUPS = [
  {
    title: 'A',
    items: [
      { label: 'Một', route: '/vita/a', icon: 'home' as const, module: 'mod_core' as const },
      { label: 'Hai', route: '/vita/b', icon: 'home' as const, module: 'mod_core' as const },
      { label: 'Ba', route: '/vita/c', icon: 'home' as const, module: 'mod_core' as const },
    ],
  },
]

describe('applyMenuConfig', () => {
  it('không cấu hình thì giữ nguyên', () => {
    expect(applyMenuConfig(GROUPS, [])).toBe(GROUPS)
  })
  it('ẩn mục hidden và xếp theo thứ tự cấu hình, mục chưa cấu hình ở cuối', () => {
    const out = applyMenuConfig(GROUPS, [
      { route: '/vita/c', hidden: false },
      { route: '/vita/a', hidden: true },
    ])
    expect(out[0]?.items.map((i) => i.route)).toEqual(['/vita/c', '/vita/b'])
  })
  it('không thêm mục lạ vào menu', () => {
    const out = applyMenuConfig(GROUPS, [{ route: '/vita/evil', hidden: false }])
    expect(out[0]?.items.map((i) => i.route)).toEqual(['/vita/a', '/vita/b', '/vita/c'])
  })
  it('nhóm hết mục thì bị bỏ', () => {
    const all = GROUPS[0]?.items.map((i) => ({ route: i.route, hidden: true })) ?? []
    expect(applyMenuConfig(GROUPS, all)).toEqual([])
  })
})

describe('rbacLogic', () => {
  it('toggleScope không sửa bản cũ, bật rồi tắt trả về rỗng', () => {
    const a = fromGrants([])
    const b = toggleScope(a, 'mod_crm', 'read', 'OWN_ONLY')
    expect(hasScope(a, 'mod_crm', 'read', 'OWN_ONLY')).toBe(false)
    expect(hasScope(b, 'mod_crm', 'read', 'OWN_ONLY')).toBe(true)
    expect(toGrants(toggleScope(b, 'mod_crm', 'read', 'OWN_ONLY'))).toEqual([])
  })
  it('toGrants ổn định thứ tự và scope', () => {
    const m = fromGrants([
      { module: 'mod_sales', action: 'write', scopes: ['OWN_ONLY', 'DEPARTMENT'] },
      { module: 'mod_crm', action: 'read', scopes: ['COMPANY_ALL'] },
    ])
    expect(toGrants(m)).toEqual([
      { module: 'mod_crm', action: 'read', scopes: ['COMPANY_ALL'] },
      { module: 'mod_sales', action: 'write', scopes: ['DEPARTMENT', 'OWN_ONLY'] },
    ])
    expect(moduleGrantCount(m, 'mod_crm')).toBe(1)
  })
  it('sameGrants và quyền nhạy cảm', () => {
    const a = fromGrants([{ module: 'm', action: 'read', scopes: ['OWN_ONLY'] }])
    expect(sameGrants(a, toggleScope(a, 'm', 'read', 'DEPARTMENT'))).toBe(false)
    expect(sameGrants(a, fromGrants([{ module: 'm', action: 'read', scopes: ['OWN_ONLY'] }]))).toBe(true)
    expect(isSensitive('delete', 'COMPANY_ALL')).toBe(true)
    expect(isSensitive('read', 'COMPANY_ALL')).toBe(false)
    expect(isSensitive('delete', 'OWN_ONLY')).toBe(false)
  })
})
