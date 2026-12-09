import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { PAGE_MAX, PAGE_SIZE_MAX, QUERY_MAX, WHITELIST, isAllowedView, kbParams, tokenExpired, totalPages } from '../../modules/portal_miniapp/logic'
import { portal_miniappRoutes } from '../../modules/portal_miniapp/routes'

describe('portal_miniapp logic', () => {
  it('kẹp tham số KB đúng giới hạn', () => {
    const r = kbParams('x'.repeat(500), 99999, 999)
    expect(r.q).toHaveLength(QUERY_MAX)
    expect(r.page).toBe(PAGE_MAX)
    expect(r.page_size).toBe(PAGE_SIZE_MAX)
    expect(kbParams('', Number.NaN, 0)).toMatchObject({ page: 1, page_size: 1 })
  })

  it('property: DocType ngoài whitelist không bao giờ được phép', () => {
    const known = new Set(WHITELIST.map((r) => r.doctype))
    fc.assert(
      fc.property(fc.array(fc.string()), fc.string().filter((d) => !known.has(d)), fc.string(), (scopes, dt, act) => {
        return !isAllowedView([...scopes, 'kb:read', 'miniapp:customer'], dt, act)
      }),
    )
  })

  it('token hết hạn khi now >= exp', () => {
    expect(tokenExpired(100, 100)).toBe(true)
    expect(tokenExpired(101, 100)).toBe(false)
    expect(totalPages(41, 20)).toBe(3)
  })

  it('routes gắn module', () => {
    expect(portal_miniappRoutes.every((r) => r.meta?.module === 'mod_portal_miniapp')).toBe(true)
  })
})
