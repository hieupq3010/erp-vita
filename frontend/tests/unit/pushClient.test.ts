import { describe, expect, it } from 'vitest'
import { derivePushState, pushErrorMessage, type PushConfig } from '../../src/core/pushClient'

const cfg: PushConfig = { enabled: true, public_key: 'k', subscribed: 0 }

describe('derivePushState', () => {
  it('máy đã bật: Đang bật, còn tắt được dù quyền/cấu hình đổi', () => {
    const s = derivePushState(cfg, true, 'granted', true)
    expect(s).toMatchObject({ kind: 'on', tone: 'success', canToggle: true })
    expect(derivePushState({ ...cfg, enabled: false }, true, 'granted', true).kind).toBe('on')
  })
  it('không hỗ trợ thắng mọi trạng thái khác và không cho bật', () => {
    const s = derivePushState(cfg, false, 'denied', false)
    expect(s).toMatchObject({ kind: 'unsupported', canToggle: false })
    expect(s.message).toMatch(/không hỗ trợ/)
  })
  it('chưa cấu hình khoá (cfg null hoặc enabled=false)', () => {
    expect(derivePushState(null, true, 'default', false).kind).toBe('unconfigured')
    expect(derivePushState({ ...cfg, enabled: false }, true, 'default', false)).toMatchObject({ kind: 'unconfigured', canToggle: false })
  })
  it('quyền bị chặn: cảnh báo kèm hướng dẫn mở lại, không cho bấm', () => {
    const s = derivePushState(cfg, true, 'denied', false)
    expect(s).toMatchObject({ kind: 'denied', tone: 'warning', canToggle: false })
    expect(s.message).toMatch(/ổ khoá/)
  })
  it('chưa bật nhưng bật được (default/granted)', () => {
    for (const perm of ['default', 'granted'])
      expect(derivePushState(cfg, true, perm, false)).toMatchObject({ kind: 'off', canToggle: true })
  })
})

describe('pushErrorMessage', () => {
  const named = (name: string): Error => Object.assign(new Error('x'), { name })
  it('đổi lỗi DOMException thành câu tiếng Việt cho từng nguyên nhân', () => {
    expect(pushErrorMessage(named('NotAllowedError'), 'f')).toMatch(/không cho phép/)
    expect(pushErrorMessage(named('AbortError'), 'f')).toMatch(/dịch vụ thông báo/)
    expect(pushErrorMessage(named('SecurityError'), 'f')).toMatch(/HTTPS/)
    expect(pushErrorMessage(named('InvalidStateError'), 'f')).toMatch(/tắt rồi bật lại/)
  })
  it('lỗi thường giữ thông điệp; không phải Error thì dùng câu dự phòng', () => {
    expect(pushErrorMessage(new Error('Bạn chưa cho phép'), 'f')).toBe('Bạn chưa cho phép')
    expect(pushErrorMessage('lạ', 'dự phòng')).toBe('dự phòng')
  })
})
