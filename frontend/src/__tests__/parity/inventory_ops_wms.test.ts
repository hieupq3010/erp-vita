import { describe, expect, it } from 'vitest'
import { inventory_opsRoutes } from '../../modules/inventory_ops'
import {
  STAGE_TONE,
  addScanned,
  deadlineTone,
  expiryTone,
  lineLotText,
  movedIndex,
  parseScan,
  parseTransfer,
  qtyText,
  transferOutstanding,
} from '../../modules/inventory_ops/wmsLogic'

describe('wmsLogic', () => {
  it('qtyText gọn số thập phân, giữ nguyên chuỗi lạ', () => {
    expect(qtyText('400.0')).toBe('400')
    expect(qtyText('1.500000')).toBe('1.5')
    expect(qtyText('abc')).toBe('abc')
  })
  it('expiryTone: đỏ/vàng/xanh', () => {
    expect(expiryTone('red').tone).toBe('danger')
    expect(expiryTone('yellow').tone).toBe('warning')
    expect(expiryTone('ok').tone).toBe('success')
    expect(expiryTone('expired').tone).toBe('danger')
    expect(expiryTone('none').tone).toBe('neutral')
  })
  it('deadlineTone chỉ nhãn khi gần/quá hạn', () => {
    expect(deadlineTone('overdue')?.tone).toBe('danger')
    expect(deadlineTone('today')?.tone).toBe('warning')
    expect(deadlineTone('soon')?.tone).toBe('info')
    expect(deadlineTone('ok')).toBeNull()
  })
  it('parseScan bỏ khoảng trắng, rỗng là null', () => {
    expect(parseScan('  LOT1 ')).toBe('LOT1')
    expect(parseScan('   ')).toBeNull()
  })
  it('addScanned báo trùng không phân biệt hoa thường', () => {
    expect(addScanned(['a1'], 'A1').duplicate).toBe(true)
    expect(addScanned(['a1'], 'b2')).toEqual({ list: ['a1', 'b2'], duplicate: false })
  })
  it('movedIndex kẹp biên', () => {
    expect(movedIndex(0, -1, 3)).toBe(0)
    expect(movedIndex(2, 1, 3)).toBe(2)
    expect(movedIndex(1, 1, 3)).toBe(2)
  })
  it('Chờ gửi luôn đỏ', () => {
    expect(STAGE_TONE['Chờ gửi']).toBe('danger')
  })
  it('lineLotText: lô chỉ định hoặc gợi ý FEFO', () => {
    expect(lineLotText('L9', [])).toContain('chỉ định')
    expect(lineLotText('', [{ lot: 'A', qty: '2.0' }])).toBe('A x 2')
    expect(lineLotText('', [])).toBe('—')
  })
  it('parseTransfer đọc payload hợp lệ, hỏng thì null', () => {
    const p = JSON.stringify({ source: 'K1', dest: 'K2', lines: [{ item: 'X', lot: '', qty: '5', received: '0', returned: '0' }] })
    expect(parseTransfer('T1', 'DRAFT', p)?.dest).toBe('K2')
    expect(parseTransfer('T1', 'DRAFT', '{')).toBeNull()
    expect(parseTransfer('T1', 'DRAFT', '{"source":1}')).toBeNull()
  })
  it('transferOutstanding không âm', () => {
    expect(transferOutstanding({ item: 'X', lot: '', qty: '10', received: '4', returned: '1' })).toBe('5')
    expect(transferOutstanding({ item: 'X', lot: '', qty: '10', received: '10', returned: '2' })).toBe('0')
  })
})

describe('inventory_ops routes (WMS)', () => {
  const paths = inventory_opsRoutes.map((r) => r.path)
  it.each(['jobs', 'jobs/:name', 'issue', 'receipt', 'transfer', 'alerts', 'stock', 'wave', 'trips', 'cash'])('có route %s', (p) => {
    expect(paths).toContain(`/vita/inventory-ops/${p}`)
  })
  it('mọi route gắn module và quyền read', () => {
    for (const r of inventory_opsRoutes) expect(r.meta).toMatchObject({ module: 'mod_inventory_ops', requires: 'read' })
  })
})
