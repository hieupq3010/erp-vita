import { describe, expect, it } from 'vitest'
import {
  canTest,
  isModuleOff,
  keyProgress,
  latencyText,
  modeLabel,
  needsModeConfirm,
  statusLabel,
  statusTone,
  type IntegrationProvider,
} from '../../src/modules/admin/integrations_logic'

const prov = (over: Partial<IntegrationProvider> = {}): IntegrationProvider => ({
  id: 'payos',
  label: 'PayOS',
  doc: '',
  mode: 'SANDBOX',
  configured: false,
  missing: [],
  fields: [
    { key: 'A', label: 'a', secret: true, required: true, present: true },
    { key: 'B', label: 'b', secret: true, required: true, present: false },
    { key: 'C', label: 'c', secret: false, required: false, present: false },
  ],
  modules: [{ id: 'mod_treasury', enabled: true }],
  last_test: null,
  ...over,
})

describe('integrations_logic', () => {
  it('status label and tone never turn unknown into OK', () => {
    expect(statusLabel('OK')).toBe('Kết nối được')
    expect(statusLabel('NOT_CONFIGURED')).toBe('Chưa cấu hình')
    expect(statusLabel(null)).toBe('Chưa kiểm tra')
    expect(statusLabel('WHATEVER')).toBe('Lỗi không xác định')
    expect(statusTone('OK')).toBe('ok')
    expect(statusTone('NOT_CONFIGURED')).toBe('warn')
    expect(statusTone('MODULE_DISABLED')).toBe('warn')
    expect(statusTone('RATE_LIMITED')).toBe('warn')
    expect(statusTone('AUTH_FAILED')).toBe('error')
    expect(statusTone('WHATEVER')).toBe('error')
    expect(statusTone(undefined)).toBe('idle')
  })
  it('only switching to production needs confirmation', () => {
    expect(needsModeConfirm('SANDBOX', 'PRODUCTION')).toBe(true)
    expect(needsModeConfirm('PRODUCTION', 'SANDBOX')).toBe(false)
    expect(needsModeConfirm('SANDBOX', 'SANDBOX')).toBe(false)
    expect(needsModeConfirm('PRODUCTION', 'PRODUCTION')).toBe(false)
  })
  it('counts only required keys', () => {
    expect(keyProgress(prov())).toEqual({ present: 1, total: 2 })
  })
  it('module off only when every related module is off', () => {
    expect(isModuleOff(prov())).toBe(false)
    expect(isModuleOff(prov({ modules: [{ id: 'm', enabled: false }] }))).toBe(true)
    expect(isModuleOff(prov({ modules: [] }))).toBe(false)
    expect(isModuleOff(prov({ modules: [{ id: 'a', enabled: false }, { id: 'b', enabled: true }] }))).toBe(false)
  })
  it('test button only locks the provider being tested', () => {
    expect(canTest(null, 'zalo')).toBe(true)
    expect(canTest('zalo', 'zalo')).toBe(false)
    expect(canTest('zalo', 'meta')).toBe(true)
  })
  it('formats latency and mode', () => {
    expect(latencyText(null)).toBe('')
    expect(latencyText(-1)).toBe('')
    expect(latencyText(120.4)).toBe('120 ms')
    expect(latencyText(1500)).toBe('1.5 s')
    expect(modeLabel('PRODUCTION')).toContain('Production')
    expect(modeLabel('SANDBOX')).toContain('Sandbox')
  })
})
