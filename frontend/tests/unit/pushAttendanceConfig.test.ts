import { describe, expect, it } from 'vitest'
import { emptyFence, fenceError, fenceToForm, settingsError } from '../../src/modules/hrm/attendanceConfig'
import { pushUnavailableReason, urlBase64ToBytes } from '../../src/core/pushClient'

describe('fenceError', () => {
  const ok = { ...emptyFence(), geofence_name: 'VP', lat: '10.77', lng: '106.7', radius_m: '150' }
  it('chấp nhận dữ liệu hợp lệ', () => expect(fenceError(ok)).toBeNull())
  it('từ chối tên rỗng, toạ độ sai, bán kính ngoài khoảng', () => {
    expect(fenceError({ ...ok, geofence_name: ' ' })).not.toBeNull()
    expect(fenceError({ ...ok, lat: '91' })).not.toBeNull()
    expect(fenceError({ ...ok, lng: 'abc' })).not.toBeNull()
    expect(fenceError({ ...ok, radius_m: '5' })).not.toBeNull()
    expect(fenceError({ ...ok, radius_m: '20000' })).not.toBeNull()
    expect(fenceError({ ...ok, lat: '' })).not.toBeNull()
  })
  it('fenceToForm giữ tên bản ghi để sửa', () => {
    const f = fenceToForm({ name: 'abc', geofence_name: 'VP', lat: 1, lng: 2, radius_m: 100, branch: 'HCM', department: '' })
    expect(f).toMatchObject({ name: 'abc', lat: '1', branch: 'HCM' })
  })
})

describe('settingsError', () => {
  it('ca kết thúc phải sau ca bắt đầu', () => {
    expect(settingsError({ shift_start: '08:00:00', shift_end: '17:00:00' })).toBeNull()
    expect(settingsError({ shift_start: '09:00', shift_end: '08:00' })).not.toBeNull()
  })
})

describe('pushUnavailableReason', () => {
  const cfg = { enabled: true, public_key: 'k', subscribed: 0 }
  it('theo thứ tự: không hỗ trợ, chưa cấu hình, bị chặn, bật được', () => {
    expect(pushUnavailableReason(cfg, false, 'default')).toMatch(/không hỗ trợ/)
    expect(pushUnavailableReason({ ...cfg, enabled: false }, true, 'default')).toMatch(/chưa cấu hình/)
    expect(pushUnavailableReason(null, true, 'default')).toMatch(/chưa cấu hình/)
    expect(pushUnavailableReason(cfg, true, 'denied')).toMatch(/chặn/)
    expect(pushUnavailableReason(cfg, true, 'default')).toBeNull()
  })
})

describe('urlBase64ToBytes', () => {
  it('giải mã base64url có và không có đệm', () => {
    expect(Array.from(urlBase64ToBytes('AQID'))).toEqual([1, 2, 3])
    expect(Array.from(urlBase64ToBytes('_-8'))).toEqual([255, 239])
  })
})
