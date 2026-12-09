import { describe, expect, it } from 'vitest'
import type { Bootstrap } from '../../src/core/access'
import { KPI_CAP, KPI_DEFS, buildKpiCards, kpiText } from '../../src/core/kpi'

const boot = (modules: Record<string, boolean>, permissions: Record<string, string[]>): Bootstrap => ({ user: 'u', modules, permissions })

describe('kpi', () => {
  it('chỉ có thẻ của module bật và có quyền đọc', () => {
    const b = boot({ mod_sales: true, mod_hrm: false, mod_inventory: true }, { mod_sales: ['read'], mod_hrm: ['read'], mod_inventory: ['write'] })
    expect(buildKpiCards(KPI_DEFS, b, {}).map((c) => c.id)).toEqual(['sales'])
  })

  it('module tắt thì không có thẻ dù quyền còn trong ma trận', () => {
    expect(buildKpiCards(KPI_DEFS, boot({ mod_tender_moq: false }, { mod_tender_moq: ['read'] }), {})).toEqual([])
  })

  it('giá trị: đếm, chưa tải, và trần "N+"', () => {
    expect(kpiText(0)).toBe('0')
    expect(kpiText(7)).toBe('7')
    expect(kpiText(null)).toBe('—')
    expect(kpiText(undefined)).toBe('—')
    expect(kpiText(KPI_CAP)).toBe(`${KPI_CAP}+`)
    const b = boot({ mod_sales: true }, { mod_sales: ['read'] })
    expect(buildKpiCards(KPI_DEFS, b, { sales: 3 })[0]?.value).toBe('3')
  })

  it('mỗi module nghiệp vụ có đúng một thẻ và đường dẫn nằm trong /vita', () => {
    const ids = KPI_DEFS.map((d) => d.id)
    expect(new Set(ids).size).toBe(ids.length)
    expect(KPI_DEFS.every((d) => d.route.startsWith('/vita/'))).toBe(true)
  })
})
