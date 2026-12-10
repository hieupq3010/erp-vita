import { describe, expect, it } from 'vitest'
import { filterRows, formatCell, isNumericCell, REPORT_NAMES, toCsv } from '../../src/modules/accounting_reports/logic'
import { allocationProblem, voucherProblem, wholeVnd } from '../../src/modules/treasury/paymentsApi'

describe('báo cáo kế toán: 4 báo cáo mới', () => {
  it('liệt kê đủ 9 báo cáo gồm 4 báo cáo bổ sung', () => {
    expect(REPORT_NAMES).toEqual(expect.arrayContaining(['payable', 'sales_invoices', 'sales_summary', 'stock_movement']))
    expect(REPORT_NAMES).toHaveLength(9)
  })
  it('định dạng số bằng chuỗi, không float', () => {
    expect(formatCell('1234567.50')).toBe('1.234.567,5')
    expect(formatCell('-1800000.0')).toBe('-1.800.000')
    expect(formatCell('12345678901234567.25')).toBe('12.345.678.901.234.567,25')
    expect(formatCell('Công ty A')).toBe('Công ty A')
    expect(isNumericCell('2026-03-01')).toBe(false)
  })
  it('lọc dòng không phân biệt dấu và hoa thường', () => {
    const rows = [['Găng tay', '10'], ['Khẩu trang', '5']]
    expect(filterRows(rows, 'gang')).toEqual([['Găng tay', '10']])
    expect(filterRows(rows, '  ')).toHaveLength(2)
    expect(filterRows(rows, 'xyz')).toEqual([])
  })
  it('CSV chống formula injection', () => {
    const csv = toCsv({ title: 't', columns: ['a'], rows: [['=1+1'], ['-5']], totals: [], note: '' })
    expect(csv).toContain("'=1+1")
    expect(csv).toContain('-5')
  })
})

describe('phiếu chi và đối chiếu', () => {
  it('wholeVnd lấy phần nguyên', () => {
    expect(wholeVnd('1850000.0')).toBe('1850000')
    expect(wholeVnd('0.99')).toBe('0')
    expect(wholeVnd('abc')).toBe('')
    expect(wholeVnd('-5')).toBe('')
  })
  it('voucherProblem', () => {
    expect(voucherProblem({ book: '', payee: 'A', amount: '10' })).not.toBeNull()
    expect(voucherProblem({ book: 'QT', payee: ' ', amount: '10' })).not.toBeNull()
    expect(voucherProblem({ book: 'QT', payee: 'A', amount: '0' })).not.toBeNull()
    expect(voucherProblem({ book: 'QT', payee: 'A', amount: '1.5' })).not.toBeNull()
    expect(voucherProblem({ book: 'QT', payee: 'A', amount: '5000000' })).toBeNull()
  })
  it('allocationProblem dung sai 1đ như server', () => {
    const ok = { ref: 'SINV-1', amount: '1000', remaining: '1000.0' }
    expect(allocationProblem(ok)).toBeNull()
    expect(allocationProblem({ ...ok, amount: '1001' })).toBeNull()
    expect(allocationProblem({ ...ok, amount: '1002' })).not.toBeNull()
    expect(allocationProblem({ ...ok, ref: ' ' })).not.toBeNull()
    expect(allocationProblem({ ...ok, amount: '0' })).not.toBeNull()
  })
})
