import { callMethod } from '../../core/api'
import type { ParitySettingsState } from './parity_settings'

const P = 'vita_erp.vita_core.parity_settings_api.'
const CORE = 'vita_erp.vita_core.frappe_api.'

export function fetchParitySettings(): Promise<ParitySettingsState> {
  return callMethod<ParitySettingsState>(`${P}get_settings`)
}

/** `cascade`: server tắt luôn các module phụ thuộc (sau khi người dùng xác nhận). */
export function setParityModule(module: string, enabled: boolean, cascade = false): Promise<ParitySettingsState> {
  return callMethod<ParitySettingsState>(`${P}set_module`, { module, enabled: enabled ? 1 : 0, cascade: cascade ? 1 : 0 })
}

export function setParitySubFeature(module: string, feature: string, enabled: boolean): Promise<ParitySettingsState> {
  return callMethod<ParitySettingsState>(`${P}set_sub_feature`, { module, feature, enabled: enabled ? 1 : 0 })
}

/** Bật kèm module lõi mà module parity phụ thuộc. */
export function setCoreModule(module: string, enabled: boolean): Promise<unknown> {
  return callMethod(`${CORE}set_module`, { module, enabled: enabled ? 1 : 0 })
}
