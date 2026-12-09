import { describe, expect, it } from 'vitest'
import { quotationTotals } from '../../src/core/money'
import { cocqInfo, dateExpiryBadge } from '../../src/core/status'
import { outstandingPairs, paymentError } from '../../src/modules/accounting/payment'
import { lotStatus } from '../../src/modules/inventory/lot'
import { orderLines, priceFlags } from '../../src/modules/retail/pricing'
import { parseTiers, tierItems } from '../../src/modules/retail/promo'

const TODAY = new Date(2026, 11, 9)
const iso = (offset: number): string => {
  const d = new Date(TODAY)
  d.setDate(d.getDate() + offset)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

describe('lotStatus', () => {
  it('hết hạn thắng mọi thứ, kể cả khi hồ sơ đủ', () => {
    expect(lotStatus({ expiry_date: iso(-5), custom_compliance_ready: 1 }, TODAY)).toBe('LOT_EXPIRED')
    expect(lotStatus({ expiry_date: iso(0), custom_compliance_ready: 1 }, TODAY)).toBe('LOT_EXPIRED')
  })

  it('thiếu hồ sơ CO/CQ, rồi cận date, rồi đủ điều kiện', () => {
    expect(lotStatus({ expiry_date: iso(400), custom_compliance_ready: 0 }, TODAY)).toBe('LOT_NOT_READY')
    expect(lotStatus({ expiry_date: iso(60), custom_compliance_ready: 1 }, TODAY)).toBe('LOT_NEAR_EXPIRY')
    expect(lotStatus({ expiry_date: iso(400), custom_compliance_ready: 1 }, TODAY)).toBe('LOT_READY')
    expect(lotStatus({ expiry_date: null, custom_compliance_ready: '1' }, TODAY)).toBe('LOT_READY')
  })
})

describe('status helpers', () => {
  it('nhãn CO/CQ; thiếu giá trị là chưa có hồ sơ', () => {
    expect(cocqInfo('VERIFIED').tone).toBe('success')
    expect(cocqInfo('PENDING').tone).toBe('warning')
    expect(cocqInfo('REJECTED').tone).toBe('danger')
    expect(cocqInfo(null).label).toBe('Chưa có')
  })

  it('badge hạn theo ngày với ngưỡng riêng', () => {
    expect(dateExpiryBadge(iso(-2), TODAY).tone).toBe('danger')
    expect(dateExpiryBadge(iso(10), TODAY, 30).tone).toBe('warning')
    expect(dateExpiryBadge(iso(100), TODAY, 30).tone).toBe('success')
    expect(dateExpiryBadge(null, TODAY).tone).toBe('neutral')
  })
})

describe('parseTiers', () => {
  it('chấp nhận danh sách trần và dạng {items, tiers}, sắp theo ngưỡng', () => {
    const list = '[{"name":"Vàng","min_bags":"500"},{"name":"Bạc","min_bags":"100"}]'
    expect(parseTiers(list).map((t) => t.name)).toEqual(['Bạc', 'Vàng'])
    expect(parseTiers(`{"items":["A"],"tiers":${list}}`)).toHaveLength(2)
  })

  it('JSON hỏng, bậc sai định dạng hoặc ngưỡng âm bị bỏ qua', () => {
    expect(parseTiers('not json')).toEqual([])
    expect(parseTiers('[]')).toEqual([])
    expect(parseTiers(undefined)).toEqual([])
    expect(parseTiers('[{"name":"X","min_bags":"-1"},{"min_bags":"3"},{"name":"Y","min_bags":"abc"}]')).toEqual([])
  })

  it('SKU tham gia: null nghĩa là mọi SKU', () => {
    expect(tierItems('{"items":["GANG-TAY"],"tiers":[]}')).toEqual(['GANG-TAY'])
    expect(tierItems('[]')).toBeNull()
    expect(tierItems('{"tiers":[]}')).toBeNull()
    expect(tierItems('oops')).toBeNull()
  })
})

describe('orderLines / priceFlags', () => {
  it('dòng hợp lệ giữ nguyên chuỗi số Túi', () => {
    expect(orderLines([{ item: ' GANG-TAY ', qty_tui: '12.5' }])).toEqual({ lines: [{ item: 'GANG-TAY', qty_tui: '12.5' }], error: null })
  })

  it('báo lỗi theo số dòng', () => {
    expect(orderLines([]).error).toMatch(/ít nhất/)
    expect(orderLines([{ item: '', qty_tui: '1' }]).error).toMatch(/Dòng 1/)
    expect(orderLines([{ item: 'A', qty_tui: '1' }, { item: 'B', qty_tui: '0' }]).error).toMatch(/Dòng 2/)
    expect(orderLines([{ item: 'A', qty_tui: 'x' }]).error).toMatch(/lớn hơn 0/)
  })

  it('cờ trần giảm và sàn giá vốn', () => {
    expect(priceFlags({})).toEqual([])
    expect(priceFlags({ capped: true, floored: true })).toHaveLength(2)
  })
})

describe('thanh toán FIFO', () => {
  it('sắp hoá đơn cũ nhất trước, bỏ dòng còn nợ 0', () => {
    const r = outstandingPairs([
      { name: 'B', creation: '2026-02-01', outstanding: '200' },
      { name: 'A', creation: '2026-01-01', outstanding: '100.50' },
      { name: 'C', creation: '2026-03-01', outstanding: '0' },
    ])
    expect(r).toEqual({ pairs: [['A', '100.50'], ['B', '200']], error: null })
  })

  it('còn nợ sai định dạng hoặc âm là lỗi', () => {
    expect(outstandingPairs([{ name: 'A', creation: '1', outstanding: '-1' }]).error).toMatch(/A/)
    expect(outstandingPairs([{ name: 'A', creation: '1', outstanding: 'abc' }]).error).toMatch(/A/)
  })

  it('số tiền thanh toán', () => {
    expect(paymentError('')).toMatch(/Nhập/)
    expect(paymentError('-5')).toMatch(/không hợp lệ/)
    expect(paymentError('abc')).toMatch(/không hợp lệ/)
    expect(paymentError('1000')).toBeNull()
  })
})

describe('quotationTotals có chiết khấu (hoá đơn nháp)', () => {
  it('chiết khấu phần trăm áp trước thuế, tách thuế theo dòng', () => {
    const t = quotationTotals([{ qty: '2', unit_price: '1000', discount: '10', tax_rate: '10' }], false)
    expect(t).toEqual({ net: '1800.00', tax: '180.00', total: '1980.00' })
  })

  it('không chiết khấu thì giữ hành vi cũ', () => {
    expect(quotationTotals([{ qty: '1', unit_price: '100', tax_rate: '10' }], false)).toEqual({ net: '100.00', tax: '10.00', total: '110.00' })
  })
})
