import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'

const p = (fn: string): string => methodPath('mod_hrm', `hrm.${fn}`)

export type OutsideMode = 'ALLOW' | 'FLAG' | 'BLOCK'

export interface AttendanceSettings {
  effective_date: string
  shift_start: string
  shift_end: string
  outside_mode: OutsideMode
  enable_external_geocoding: boolean
}

export interface FenceRow {
  name: string
  geofence_name: string
  lat: number
  lng: number
  radius_m: number
  branch: string
  department: string
}

interface AttendanceConfig {
  settings: AttendanceSettings
  geofences: FenceRow[]
  outside_modes: OutsideMode[]
  branches: string[]
}

export interface FenceForm {
  name: string
  geofence_name: string
  lat: string
  lng: string
  radius_m: string
  branch: string
}

export const OUTSIDE_LABEL: Readonly<Record<OutsideMode, string>> = {
  ALLOW: 'Cho phép chấm công ngoài văn phòng',
  FLAG: 'Cho phép nhưng đánh dấu ngoài vùng',
  BLOCK: 'Chặn chấm công ngoài văn phòng',
}

export const emptyFence = (): FenceForm => ({ name: '', geofence_name: '', lat: '', lng: '', radius_m: '100', branch: '' })

export const fenceToForm = (f: FenceRow): FenceForm => ({
  name: f.name,
  geofence_name: f.geofence_name,
  lat: String(f.lat),
  lng: String(f.lng),
  radius_m: String(f.radius_m),
  branch: f.branch,
})

/** Kiểm nhanh ở FE (mirror domain backend); server vẫn là nơi quyết định. Trả thông báo lỗi hoặc null. */
export function fenceError(f: FenceForm): string | null {
  if (f.geofence_name.trim() === '') return 'Nhập tên văn phòng.'
  const lat = Number(f.lat)
  const lng = Number(f.lng)
  const rad = Number(f.radius_m)
  if (f.lat.trim() === '' || f.lng.trim() === '' || !Number.isFinite(lat) || !Number.isFinite(lng)) return 'Vĩ độ và kinh độ phải là số.'
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return 'Tọa độ ngoài phạm vi (vĩ độ ±90, kinh độ ±180).'
  if (!Number.isFinite(rad) || rad < 10 || rad > 10_000) return 'Bán kính phải từ 10 đến 10.000 m.'
  return null
}

export function settingsError(s: Pick<AttendanceSettings, 'shift_start' | 'shift_end'>): string | null {
  return s.shift_end <= s.shift_start ? 'Giờ kết thúc ca phải sau giờ bắt đầu.' : null
}

export const fetchAttendanceConfig = (): Promise<AttendanceConfig> => callRead(p('attendance_config'))

export const saveAttendanceSettings = (s: AttendanceSettings): Promise<{ settings: AttendanceSettings; changed: string[] }> =>
  callMethod(p('save_attendance_settings'), { effective_date: s.effective_date, shift_start: s.shift_start, shift_end: s.shift_end, outside_mode: s.outside_mode })

export const saveGeofence = (f: FenceForm): Promise<{ name: string }> =>
  callMethod(p('save_geofence'), { name: f.name, geofence_name: f.geofence_name.trim(), lat: Number(f.lat), lng: Number(f.lng), radius_m: Number(f.radius_m), branch: f.branch })

export const deleteGeofence = (name: string): Promise<{ deleted: boolean }> => callMethod(p('delete_geofence'), { name })
