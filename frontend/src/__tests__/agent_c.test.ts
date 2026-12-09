import { describe, expect, it } from 'vitest'
import { IMPORT_STATUS_LABEL, parseCsv } from '../modules/crm/importLogic'
import { handoverProblem, sumAmounts } from '../modules/treasury/handoverApi'

describe('parseCsv', () => {
  it('đọc dấu phẩy, ngoặc kép và xuống dòng trong ô', () => {
    const rows = parseCsv('NAME,COMPANY_TITLE,PHONE\n"An, Văn","Cty ""A""",0901234567\r\nBình,Cty B,0912345678\n')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toEqual({ NAME: 'An, Văn', COMPANY_TITLE: 'Cty "A"', PHONE: '0901234567' })
    expect(rows[1]?.['NAME']).toBe('Bình')
  })
  it('tự nhận dấu chấm phẩy và bỏ BOM, dòng trống', () => {
    const rows = parseCsv('﻿name;phone\n\nCường;0933555666\n')
    expect(rows).toEqual([{ name: 'Cường', phone: '0933555666' }])
  })
  it('chỉ có tiêu đề hoặc rỗng thì không có dòng', () => {
    expect(parseCsv('')).toEqual([])
    expect(parseCsv('a,b\n')).toEqual([])
    expect(IMPORT_STATUS_LABEL['DUPLICATE']).toBe('Trùng')
  })
})

describe('bàn giao tiền', () => {
  const items = [
    { job: 'J1', amount: '1000000' },
    { job: 'J2', amount: '500000' },
  ]
  it('cộng số nguyên không dùng float', () => {
    expect(sumAmounts(items)).toBe('1500000')
    expect(sumAmounts([{ job: 'x', amount: '9007199254740993' }, { job: 'y', amount: '1' }])).toBe('9007199254740994')
    expect(sumAmounts([{ job: 'x', amount: 'abc' }])).toBe('0')
  })
  it('báo lỗi trước khi gửi', () => {
    const ok = { owner: 'Chủ A', receiver: 'u@x', items, advance: '200000' }
    expect(handoverProblem(ok)).toBeNull()
    expect(handoverProblem({ ...ok, owner: '' })).toMatch(/chủ hàng/)
    expect(handoverProblem({ ...ok, receiver: '' })).toMatch(/người nhận/)
    expect(handoverProblem({ ...ok, advance: '2000000' })).toMatch(/Phí ship/)
    expect(handoverProblem({ ...ok, advance: '-5' })).toMatch(/Phí ship/)
    expect(handoverProblem({ ...ok, items: [{ job: 'J1', amount: '0' }] })).toMatch(/lớn hơn 0/)
    expect(handoverProblem({ ...ok, items: [items[0] ?? { job: '', amount: '' }, items[0] ?? { job: '', amount: '' }] })).toMatch(/trùng/)
  })
})
