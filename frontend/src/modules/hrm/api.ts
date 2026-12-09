import { callMethod, callRead, listDocs } from '../../core/api'
import { methodPath } from '../../core/docConfig'

const p = (fn: string): string => methodPath('mod_hrm', `hrm.${fn}`)

export interface DayInfo {
  date: string
  status: string
  cong: string
  cong_leave: string
  late_min: number
  early_min: number
  hours: string
  needs_explanation: boolean
  punches: number
}

export interface Balance {
  year: number
  carryover: string
  accrued_ytd: string
  approved_used: string
  pending_reserved: string
  remaining: string
}

export interface CheckinResult {
  name: string
  inside_geofence: boolean
  geofence: string | null
  distance_m: number | null
  geocoding_queued: boolean
}

export interface LeaveArgs {
  leave_type: string
  from_date: string
  to_date: string
  from_half: 0 | 1
  to_half: 0 | 1
}

export interface LeaveSim {
  days?: string | number
  remaining_after?: string | number
  chain?: unknown[]
}

export type Row = Record<string, unknown>

export const fetchMyDay = (date?: string): Promise<DayInfo> => callRead(p('my_day'), date === undefined ? {} : { date })
export const fetchMyBalance = (year?: number): Promise<Balance> => callRead(p('my_balance'), year === undefined ? {} : { year })
export const sendCheckin = (lat: number, lng: number, accuracy: number): Promise<CheckinResult> => callMethod(p('checkin'), { lat, lng, accuracy })
export const requestLeave = (a: LeaveArgs): Promise<{ name: string }> => callMethod(p('request_leave'), { ...a })
export const simulateLeave = (a: LeaveArgs): Promise<LeaveSim> => callRead(p('simulate_leave_request'), { ...a })
export const cancelLeave = (name: string): Promise<unknown> => callMethod(p('cancel_leave'), { name })
export const decideLeave = (name: string, approve: boolean): Promise<unknown> => callMethod(p('decide_leave'), { name, approve: approve ? 1 : 0 })

export const fetchEmployees = (): Promise<Row[]> => listDocs<Row>('Employee', {}, { limit: 500 })
export const fetchGeofences = (): Promise<Row[]> => listDocs<Row>('Vita Geofence')
export const fetchLeaves = (user: string | null): Promise<Row[]> =>
  listDocs<Row>('Vita Leave Request', user === null ? {} : { owner: user }, { limit: 200, orderBy: 'modified desc' })
export const fetchMyApprovals = (user: string): Promise<Row[]> => listDocs<Row>('Vita Approval Request', { requester: user }, { limit: 200, orderBy: 'modified desc' })
export const submitTrip = (from: string, to: string): Promise<{ name: string }> => callMethod(methodPath('mod_approvals', 'endpoints.submit_business_trip'), { trip_from: from, trip_to: to })
