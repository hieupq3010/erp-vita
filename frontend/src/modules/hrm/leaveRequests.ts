import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import { tripErrors } from './trip'

const p = (fn: string): string => methodPath('mod_hrm', `hrm.${fn}`)

export type Scope = 'mine' | 'waiting' | 'all'
export type RequestKind = 'leave' | 'trip'

export interface LeaveRow {
  name: string
  employee: string
  employee_name: string
  leave_type: string
  from_date: string
  to_date: string
  from_half: boolean
  to_half: boolean
  days: string
  status: string
  owner: string
}

export interface ChainStep {
  code: string
  label: string
  state: 'done' | 'current' | 'todo' | 'rejected'
}

export interface LeaveDetail extends LeaveRow {
  chain: ChainStep[]
  actions: { edit: boolean; delete: boolean; submit: boolean; approve: boolean; cancel: boolean }
}

export interface LeaveOptions {
  leave_types: { value: string; draws_balance: boolean }[]
  remaining: string
  year: number
  chain: { code: string; label: string }[]
  can_create: boolean
}

export interface RequestForm {
  kind: RequestKind
  leave_type: string
  from_date: string
  to_date: string
  from_half: boolean
  to_half: boolean
}

export const SCOPE_LABEL: Readonly<Record<Scope, string>> = { mine: 'Của tôi', waiting: 'Chờ tôi duyệt', all: 'Tất cả' }
export const KIND_LABEL: Readonly<Record<RequestKind, string>> = { leave: 'Nghỉ phép', trip: 'Đi công tác' }
export const STATUS_LABEL: Readonly<Record<string, string>> = { Draft: 'Nháp', 'Pending Approval': 'Chờ duyệt', Approved: 'Đã duyệt', Rejected: 'Từ chối/Huỷ' }
export const STATUS_TONE: Readonly<Record<string, 'neutral' | 'warning' | 'success' | 'danger'>> = { Draft: 'neutral', 'Pending Approval': 'warning', Approved: 'success', Rejected: 'danger' }
export const STEP_TONE: Readonly<Record<ChainStep['state'], 'neutral' | 'info' | 'success' | 'danger'>> = { todo: 'neutral', current: 'info', done: 'success', rejected: 'danger' }

/** Lỗi theo trường của form hợp nhất; rỗng nghĩa là hợp lệ. Server kiểm lại (quỹ phép, trùng đơn, ngày làm việc). */
export function requestErrors(f: RequestForm): Record<string, string> {
  if (f.kind === 'trip') return tripErrors(f.from_date, f.to_date)
  const e: Record<string, string> = {}
  if (f.leave_type === '') e['leave_type'] = 'Chọn loại nghỉ'
  if (f.from_date === '') e['from_date'] = 'Chọn ngày bắt đầu'
  if (f.to_date === '') e['to_date'] = 'Chọn ngày kết thúc'
  else if (f.from_date !== '' && f.to_date < f.from_date) e['to_date'] = 'Ngày kết thúc không được trước ngày bắt đầu'
  if (f.from_date !== '' && f.from_date.slice(0, 4) !== f.to_date.slice(0, 4) && f.to_date !== '') e['to_date'] = 'Đơn nghỉ không được vắt qua hai năm, hãy tách thành hai đơn'
  return e
}

/** Mô tả buổi của hai đầu khoảng nghỉ. */
export function halfText(r: Pick<LeaveRow, 'from_half' | 'to_half' | 'from_date' | 'to_date'>): string {
  if (r.from_date === r.to_date && (r.from_half || r.to_half)) return 'Nửa ngày'
  const parts: string[] = []
  if (r.from_half) parts.push('ngày đầu chỉ nghỉ buổi chiều')
  if (r.to_half) parts.push('ngày cuối chỉ nghỉ buổi sáng')
  return parts.length === 0 ? 'Cả ngày' : parts.join(', ')
}

export const fetchOptions = (): Promise<LeaveOptions> => callRead<LeaveOptions>(p('leave_options'), {})
export const fetchRequests = (scope: Scope): Promise<{ scope: Scope; rows: LeaveRow[] }> => callRead(p('list_requests'), { scope })
export const fetchRequest = (name: string): Promise<LeaveDetail> => callRead<LeaveDetail>(p('request_detail'), { name })
export const saveDraft = (f: RequestForm, name = ''): Promise<{ name: string; days: string }> =>
  callMethod(p('save_draft'), { leave_type: f.leave_type, from_date: f.from_date, to_date: f.to_date, from_half: f.from_half ? 1 : 0, to_half: f.to_half ? 1 : 0, name })
export const deleteDraft = (name: string): Promise<{ name: string }> => callMethod(p('delete_draft'), { name })
export const submitLeave = (f: RequestForm, draft = ''): Promise<{ name: string; status: string }> =>
  callMethod(p('request_leave'), { leave_type: f.leave_type, from_date: f.from_date, to_date: f.to_date, from_half: f.from_half ? 1 : 0, to_half: f.to_half ? 1 : 0, draft })
