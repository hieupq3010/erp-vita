import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, describeError } from '../../src/core/apiError'
import { csrfFrom, newRequestId } from '../../src/core/requestId'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

afterEach(() => vi.unstubAllGlobals())

describe('newRequestId', () => {
  it('dùng crypto.randomUUID khi có', () => {
    vi.stubGlobal('crypto', { randomUUID: () => 'fixed-id' })
    expect(newRequestId()).toBe('fixed-id')
  })
  it('fallback getRandomValues cho ra UUID v4 hợp lệ', () => {
    vi.stubGlobal('crypto', { getRandomValues: (b: Uint8Array) => b.fill(255) })
    expect(newRequestId()).toMatch(UUID)
  })
  it('fallback Math.random khi không có crypto, mỗi lần một giá trị khác', () => {
    vi.stubGlobal('crypto', undefined)
    const a = newRequestId()
    expect(a).toMatch(UUID)
    expect(newRequestId()).not.toBe(a)
  })
})

describe('csrfFrom', () => {
  it('đọc csrf hợp lệ', () => expect(csrfFrom({ csrf: 'tok' })).toBe('tok'))
  it.each([undefined, null, 'x', {}, { csrf: 1 }])('trả rỗng với %j', (v) => expect(csrfFrom(v)).toBe(''))
})

describe('describeError', () => {
  it('kèm mã yêu cầu của server', () => {
    const e = new ApiError(500, 'ERR_UNKNOWN', 'hỏng', 'rid-1')
    expect(describeError(e, 'x')).toBe('ERR_UNKNOWN: hỏng (mã yêu cầu rid-1)')
  })
  it('không có mã yêu cầu thì giữ định dạng cũ', () => {
    expect(describeError(new ApiError(409, 'ERR_CONFLICT', 'trùng'), 'x')).toBe('ERR_CONFLICT: trùng')
  })
  it('lỗi lạ dùng thông điệp dự phòng', () => expect(describeError(new Error('a'), 'dự phòng')).toBe('dự phòng'))
})
