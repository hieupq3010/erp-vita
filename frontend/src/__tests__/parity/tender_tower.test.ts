import { describe, expect, it } from 'vitest'
import { fieldsPayload, parseWatchers, validateFields, validateTaskRows, validateWatchers, emptyFields } from '../../modules/tender_kanban/packageLogic'
import { barPct, counted, draftTotals, isBalanced, lockReasonText, nonNegative, signedNonZero, sumDecimal, validateLines, cleanLines, emptyLine } from '../../modules/tender/towerLogic'

describe('towerLogic', () => {
  it('barPct kẹp 0..100', () => {
    expect(barPct('42.5')).toBe(42.5)
    expect(barPct('180')).toBe(100)
    expect(barPct('-3')).toBe(0)
    expect(barPct('abc')).toBe(0)
  })

  it('nonNegative / signedNonZero', () => {
    expect(nonNegative('12.5')).toBe('12.5')
    expect(nonNegative('-1')).toBeNull()
    expect(nonNegative('')).toBeNull()
    expect(signedNonZero('-50')).toBe('-50')
    expect(signedNonZero('0')).toBeNull()
    expect(signedNonZero('x')).toBeNull()
  })

  it('sumDecimal chính xác không dùng float', () => {
    expect(sumDecimal(['0.1', '0.2'])).toBe('0.3')
    expect(sumDecimal(['1000000000000000000.01', '0.99'])).toBe('1000000000000000001')
    expect(sumDecimal([])).toBe('0')
  })

  it('isBalanced: tổng phân bổ == tổng gốc', () => {
    expect(isBalanced('100', ['33.34', '33.33', '33.33'])).toBe(true)
    expect(isBalanced('100', ['33.33', '33.33', '33.33'])).toBe(false)
  })

  it('counted: đối tác chưa xác nhận và dòng đã rút không tính', () => {
    expect(counted({ participant_type: 'EXTERNAL_PARTNER', commitment_status: 'PROPOSED' })).toBe(false)
    expect(counted({ participant_type: 'EXTERNAL_PARTNER', commitment_status: 'DEPOSITED' })).toBe(true)
    expect(counted({ participant_type: 'INTERNAL_DEMAND', commitment_status: 'PROPOSED' })).toBe(true)
    expect(counted({ participant_type: 'INTERNAL_DEMAND', commitment_status: 'WITHDRAWN' })).toBe(false)
  })

  it('draftTotals chỉ cộng dòng được tính', () => {
    const a = { ...emptyLine(), participant: 'A', qty: '10', fob_value: '100' }
    const b = { ...emptyLine(), participant: 'B', participant_type: 'EXTERNAL_PARTNER', qty: '5', fob_value: '50' }
    expect(draftTotals([a, b])).toEqual({ qty: '10', value: '100' })
  })

  it('validateLines + cleanLines', () => {
    expect(validateLines([emptyLine()])).toContain('Dòng 1')
    const ok = { ...emptyLine(), participant: ' A ', qty: '3' }
    expect(validateLines([ok])).toBeNull()
    expect(validateLines([{ ...ok, qty: '-1' }])).toContain('số lượng')
    expect(cleanLines([ok])[0]).toMatchObject({ participant: 'A', qty: '3', fob_value: '0' })
  })

  it('lockReasonText dịch mã, giữ nguyên mã lạ', () => {
    expect(lockReasonText('MOQ_NOT_MET')).toContain('MOQ')
    expect(lockReasonText('X')).toBe('X')
  })
})

describe('packageLogic', () => {
  it('validateFields', () => {
    expect(validateFields(emptyFields())).toContain('Tên gói thầu')
    const f = { ...emptyFields(), tender_name: 'G1', customer: 'BV A' }
    expect(validateFields(f)).toBeNull()
    expect(validateFields({ ...f, bid_value: '100', guarantee_amount: '200' })).toContain('Bảo lãnh')
    expect(validateFields({ ...f, bid_value: '-1' })).toContain('không âm')
    expect(validateFields({ ...f, bid_value: '1000000.50', guarantee_amount: '1000000.5' })).toBeNull()
  })

  it('fieldsPayload bỏ trường rỗng', () => {
    expect(fieldsPayload({ ...emptyFields(), tender_name: ' G1 ' })).toEqual({ tender_name: 'G1' })
  })

  it('parseWatchers bỏ trùng và người đã phụ trách; giới hạn 30', () => {
    expect(parseWatchers('a@x\nb@x, a@x;c@x', ['c@x'])).toEqual(['a@x', 'b@x'])
    expect(validateWatchers(Array.from({ length: 31 }, (_, i) => `u${i}`))).toContain('30')
    expect(validateWatchers(['a'])).toBeNull()
  })

  it('validateTaskRows: 1..20 dòng có tiêu đề', () => {
    const row = { title: 'Việc', assignee: '', due_date: '' }
    expect(validateTaskRows([])).toContain('Chưa có')
    expect(validateTaskRows(Array.from({ length: 21 }, () => row))).toContain('20')
    expect(validateTaskRows([{ ...row, title: ' ' }])).toContain('Dòng 1')
    expect(validateTaskRows([row])).toBeNull()
  })
})
