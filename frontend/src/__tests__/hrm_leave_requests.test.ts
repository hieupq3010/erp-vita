import { describe, expect, it } from 'vitest'
import { halfText, requestErrors, type RequestForm } from '../modules/hrm/leaveRequests'

const base: RequestForm = { kind: 'leave', leave_type: 'Phép năm', from_date: '2026-12-09', to_date: '2026-12-10', from_half: false, to_half: false }

describe('form đơn từ hợp nhất', () => {
  it('đơn nghỉ hợp lệ không có lỗi', () => {
    expect(requestErrors(base)).toEqual({})
  })

  it('bắt buộc loại nghỉ và ngày, ngày kết thúc không trước ngày bắt đầu', () => {
    expect(requestErrors({ ...base, leave_type: '' })['leave_type']).toBeDefined()
    expect(requestErrors({ ...base, from_date: '', to_date: '' })).toMatchObject({ from_date: expect.any(String), to_date: expect.any(String) })
    expect(requestErrors({ ...base, to_date: '2026-12-08' })['to_date']).toMatch(/không được trước/)
  })

  it('không cho nghỉ vắt qua hai năm', () => {
    expect(requestErrors({ ...base, from_date: '2026-12-30', to_date: '2027-01-02' })['to_date']).toMatch(/hai năm/)
  })

  it('đơn công tác dùng luật công tác (tối đa 62 ngày)', () => {
    expect(requestErrors({ ...base, kind: 'trip' })).toEqual({})
    expect(requestErrors({ ...base, kind: 'trip', from_date: '2026-01-01', to_date: '2026-04-01' })['to']).toMatch(/62/)
  })

  it('mô tả buổi nghỉ', () => {
    expect(halfText({ from_date: '2026-12-09', to_date: '2026-12-09', from_half: true, to_half: false })).toBe('Nửa ngày')
    expect(halfText({ from_date: '2026-12-09', to_date: '2026-12-11', from_half: true, to_half: true })).toMatch(/buổi chiều.*buổi sáng/)
    expect(halfText({ from_date: '2026-12-09', to_date: '2026-12-11', from_half: false, to_half: false })).toBe('Cả ngày')
  })
})
