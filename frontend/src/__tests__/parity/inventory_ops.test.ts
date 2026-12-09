import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  type JobStage,
  type LotInfo,
  canApproveStocktake,
  expiryBand,
  fefoSort,
  fromScaled,
  inventory_opsRoutes,
  jobActions,
  parsePositiveQty,
  sortJobs,
  stocktakeDiffs,
  stocktakeNext,
  toScaled,
  transferActions,
  waveNext,
} from '../../modules/inventory_ops'

const TODAY = '2026-12-09'

describe('số lượng thập phân', () => {
  it('chuẩn hoá và từ chối giá trị sai', () => {
    expect(parsePositiveQty('2.50')).toBe('2.5')
    expect(parsePositiveQty('0')).toBeNull()
    expect(parsePositiveQty('-1')).toBeNull()
    expect(parsePositiveQty('1e3')).toBeNull()
    expect(parsePositiveQty('1.1234567')).toBeNull()
  })
  it('toScaled và fromScaled khứ hồi', () => {
    fc.assert(
      fc.property(fc.nat(1_000_000_000), (n) => {
        const s = fromScaled(BigInt(n))
        expect(toScaled(s)).toBe(BigInt(n))
      }),
    )
  })
})

describe('FEFO', () => {
  const lots: LotInfo[] = [
    { lot: 'N', qty: '9', expiry: null },
    { lot: 'S', qty: '1', expiry: '2027-01-10' },
    { lot: 'B', qty: '8', expiry: '2027-01-10' },
    { lot: 'X', qty: '5', expiry: '2026-12-01' },
    { lot: 'Z', qty: '0', expiry: '2027-01-01' },
  ]
  it('bỏ lô hết hạn/hết hàng, hạn sớm trước, không hạn cuối, cùng hạn tồn nhiều trước', () => {
    expect(fefoSort(lots, TODAY).map((l) => l.lot)).toEqual(['B', 'S', 'N'])
  })
  it('mọi hoán vị cho cùng thứ tự', () => {
    fc.assert(
      fc.property(fc.shuffledSubarray(lots, { minLength: lots.length }), (arr) => {
        expect(fefoSort(arr, TODAY).map((l) => l.lot)).toEqual(['B', 'S', 'N'])
      }),
    )
  })
})

describe('kiểm kê', () => {
  it('chỉ trả dòng lệch với chênh lệch = đếm - sổ', () => {
    const d = stocktakeDiffs([
      { item: 'A', lot: 'L1', book: '5', counted: '4' },
      { item: 'A', lot: 'L2', book: '3', counted: '3' },
      { item: 'B', lot: '', book: '0', counted: '2.5' },
    ])
    expect(d.map((x) => x.diff)).toEqual(['-1', '2.5'])
  })
  it('luồng trạng thái và chặn tự duyệt', () => {
    expect(stocktakeNext('PENDING_APPROVAL')).toEqual(['APPROVED', 'COUNTING', 'CANCELLED'])
    expect(stocktakeNext('ADJUSTED')).toEqual([])
    expect(canApproveStocktake('u1', 'u1')).toBe(false)
    expect(canApproveStocktake('u1', 'u2')).toBe(true)
  })
})

describe('điều chuyển, wave', () => {
  it('hai pha', () => {
    expect(transferActions('DRAFT')).toEqual(['dispatch'])
    expect(transferActions('IN_TRANSIT')).toContain('receive')
    expect(transferActions('RECEIVED')).toEqual([])
  })
  it('wave chỉ tiến theo luồng', () => {
    expect(waveNext('DRAFT')).toEqual(['RELEASED', 'CANCELLED'])
    expect(waveNext('PICKING')).toEqual(['DONE'])
    expect(waveNext('DONE')).toEqual([])
  })
})

describe('việc kho', () => {
  it('hành động theo bước', () => {
    expect(jobActions('Chờ gửi')).toEqual(['resend', 'cancel'])
    expect(jobActions('Đang giao')).toEqual(['delivered', 'delivery_failed'])
    expect(jobActions('Hoàn tất')).toEqual([])
  })
  it('sắp Chờ gửi lên đầu', () => {
    const stages: JobStage[] = ['Đang giao', 'Cần soạn', 'Chờ gửi', 'Giao lỗi', 'Đã soạn']
    expect(sortJobs(stages.map((stage) => ({ stage }))).map((j) => j.stage)).toEqual(['Chờ gửi', 'Cần soạn', 'Đã soạn', 'Đang giao', 'Giao lỗi'])
  })
  it('dải hạn dùng', () => {
    expect(expiryBand('2027-02-01', TODAY)).toBe('red')
    expect(expiryBand('2027-08-01', TODAY)).toBe('yellow')
    expect(expiryBand('2028-01-01', TODAY)).toBe('ok')
    expect(expiryBand(null, TODAY)).toBe('none')
  })
})

describe('routes', () => {
  it('đủ meta module/requires/title và nằm dưới /vita', () => {
    for (const r of inventory_opsRoutes) {
      expect(r.path.startsWith('/vita/')).toBe(true)
      expect(r.meta?.['module']).toBe('mod_inventory_ops')
      expect(r.meta?.['requires']).toBeTruthy()
      expect(r.meta?.['title']).toBeTruthy()
    }
  })
})
