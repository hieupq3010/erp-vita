import { describe, expect, it } from 'vitest'
import { routes } from '../../src/routes'

describe('route SPA', () => {
  it('mọi path nằm dưới /vita (hoặc là catch-all) để tải lại trang vẫn được Frappe chuyển vào SPA', () => {
    const bad = routes.map((r) => r.path).filter((p) => !(p === '/vita' || p.startsWith('/vita/') || p.startsWith('/:rest')))
    expect(bad).toEqual([])
  })

  it('/vita và /vita/ chuyển về trang chủ; forbidden và admin nằm dưới /vita', () => {
    const paths = routes.map((r) => r.path)
    expect(paths).toEqual(expect.arrayContaining(['/vita', '/vita/', '/vita/home', '/vita/forbidden', '/vita/admin/modules', '/vita/admin/rbac']))
    for (const p of ['/vita', '/vita/']) expect(routes.find((r) => r.path === p)?.redirect).toBe('/vita/home')
  })
})
