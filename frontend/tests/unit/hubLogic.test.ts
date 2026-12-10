import { describe, expect, it } from 'vitest'
import {
  actionHint,
  compactVnd,
  countByGroup,
  countdown,
  daysText,
  deadlineTone,
  filterQueue,
  formatPct,
  formatQty,
  leadNote,
  lockReason,
  poolColumn,
  primaryAction,
  segmentWidths,
} from '../../src/modules/tender/hubLogic'
import type { QueueItem, Segment } from '../../src/modules/tender/hubTypes'

const item = (kind: QueueItem['kind'], action: QueueItem['action'] = null): QueueItem => ({
  key: kind,
  kind,
  severity: 'high',
  severity_label: 'Cao',
  due_in_days: 3,
  title: kind,
  detail: '',
  route: '/vita/tender/dashboard',
  action,
})

describe('formatQty / formatPct / compactVnd', () => {
  it('nhóm nghìn kiểu VN, bỏ số 0 thừa, giữ nguyên chuỗi sai', () => {
    expect(formatQty('12000')).toBe('12.000')
    expect(formatQty('1234567.50')).toBe('1.234.567,5')
    expect(formatQty('0.000')).toBe('0')
    expect(formatQty('-1500')).toBe('-1.500')
    expect(formatQty('abc')).toBe('abc')
    expect(formatQty('')).toBe('—')
    expect(formatQty(null)).toBe('—')
  })
  it('phần trăm làm tròn 1 chữ số', () => {
    expect(formatPct('58.3')).toBe('58,3%')
    expect(formatPct('100')).toBe('100%')
    expect(formatPct('x')).toBe('x')
    expect(formatPct(undefined)).toBe('—')
  })
  it('tiền gọn cho thẻ KPI', () => {
    expect(compactVnd('8655600000')).toBe('8,66 tỷ')
    expect(compactVnd('320000000')).toBe('320 triệu')
    expect(compactVnd('950000')).toBe('950.000')
    expect(compactVnd(null)).toBe('—')
    expect(compactVnd('x')).toBe('—')
  })
})

describe('countdown / deadlineTone / daysText', () => {
  it('đếm ngược theo giờ của server', () => {
    expect(countdown(null)).toBe('Chưa đặt hạn chốt')
    expect(countdown(0)).toBe('Đã quá hạn chốt')
    expect(countdown(-5)).toBe('Đã quá hạn chốt')
    expect(countdown(18)).toBe('Còn 18 giờ')
    expect(countdown(48)).toBe('Còn 2 ngày')
    expect(countdown(53)).toBe('Còn 2 ngày 5 giờ')
  })
  it('ngưỡng 24 giờ đỏ, 72 giờ vàng', () => {
    expect(deadlineTone(24)).toBe('danger')
    expect(deadlineTone(25)).toBe('warning')
    expect(deadlineTone(72)).toBe('warning')
    expect(deadlineTone(73)).toBe('neutral')
    expect(deadlineTone(null)).toBe('neutral')
  })
  it('nhãn ngày', () => {
    expect(daysText(-3)).toBe('Quá hạn 3 ngày')
    expect(daysText(0)).toBe('Hôm nay')
    expect(daysText(5)).toBe('Còn 5 ngày')
    expect(daysText(null)).toBe('—')
  })
})

describe('segmentWidths', () => {
  const seg = (key: Segment['key'], pct: string): Segment => ({ key, qty: '1', pct })
  it('giữ nguyên khi tổng <= 100', () => {
    const w = segmentWidths([seg('INTERNAL_REQUIRED', '45'), seg('PARTNER', '30'), seg('SHORTFALL', '25')])
    expect(w.map((x) => x.width)).toEqual([45, 30, 25])
  })
  it('kẹp để tổng không vượt 100 và bỏ giá trị sai/âm', () => {
    const w = segmentWidths([seg('INTERNAL_REQUIRED', '80'), seg('PARTNER', '50'), seg('SHORTFALL', 'x'), seg('INTERNAL_PLANNED', '-4')])
    expect(w.map((x) => x.width)).toEqual([80, 20, 0, 0])
    expect(w.reduce((n, x) => n + x.width, 0)).toBeLessThanOrEqual(100)
  })
})

describe('poolColumn', () => {
  it('gom 7 trạng thái vào 4 cột', () => {
    expect(poolColumn({ status: 'OPEN_INTERNAL' })).toBe('OPEN')
    expect(poolColumn({ status: 'OPEN_COPURCHASE' })).toBe('OPEN')
    expect(poolColumn({ status: 'DEADLINE_ALERT' })).toBe('OPEN')
    expect(poolColumn({ status: 'MOQ_MET' })).toBe('READY')
    expect(poolColumn({ status: 'EXCEPTION_APPROVAL' })).toBe('REVIEW')
    expect(poolColumn({ status: 'LOCKED' })).toBe('DONE')
    expect(poolColumn({ status: 'PO_ISSUED' })).toBe('DONE')
  })
})

describe('hàng đợi hành động', () => {
  const q = [item('CALL_OFF_PENDING'), item('CALL_OFF_RED'), item('DEMAND'), item('POOL_DEADLINE'), item('LOT_WATCH')]
  it('lọc theo nhóm và đếm', () => {
    expect(filterQueue(q, 'all')).toHaveLength(5)
    expect(filterQueue(q, 'call_off').map((i) => i.kind)).toEqual(['CALL_OFF_PENDING', 'CALL_OFF_RED'])
    expect(countByGroup(q, 'demand')).toBe(1)
    expect(countByGroup(q, 'contract')).toBe(0)
    expect(filterQueue(q, 'khong-co')).toHaveLength(5)
  })
  it('hint chỉ hiện khi hành động bị khoá', () => {
    expect(actionHint({ action: null })).toBe('')
    expect(actionHint({ action: { key: 'X', method: 'x', params: {}, allowed: true, reason: '' } })).toBe('')
    expect(actionHint({ action: { key: 'X', method: 'x', params: {}, allowed: false, reason: 'Chỉ Thủ kho' } })).toBe('Chỉ Thủ kho')
  })
  it('hành động chính là hành động đầu tiên được phép', () => {
    expect(primaryAction([{ key: 'A', allowed: false }, { key: 'B', allowed: true }, { key: 'C', allowed: true }])?.key).toBe('B')
    expect(primaryAction([{ key: 'A', allowed: false }])).toBeNull()
    expect(primaryAction([])).toBeNull()
  })
})

describe('leadNote / lockReason', () => {
  it('nêu phương thức khuyến nghị và hạn đặt biển', () => {
    expect(leadNote('LOCAL', '2026-10-21')).toBe('Khuyến nghị: Mua nội địa. Hạn đặt biển 21/10/2026')
    expect(leadNote('SEA', null)).toBe('Khuyến nghị: Đường biển')
    expect(leadNote('XYZ', '')).toBe('Khuyến nghị: XYZ')
  })
  it('mã lý do khoá rổ ra tiếng Việt, mã lạ giữ nguyên', () => {
    expect(lockReason('MOQ_NOT_MET')).toContain('MOQ')
    expect(lockReason('MISSING_IMPORTER_ENTITY')).toContain('pháp nhân')
    expect(lockReason('WHAT')).toBe('WHAT')
  })
})
