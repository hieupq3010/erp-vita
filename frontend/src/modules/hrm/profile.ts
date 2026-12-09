import { callMethod, callRead, listDocs } from '../../core/api'
import { methodPath } from '../../core/docConfig'

const p = (fn: string): string => methodPath('mod_hrm', `hrm.${fn}`)

export interface PositionOption {
  designation: string
  primary: boolean
  active: boolean
}

export interface Profile {
  id: string
  name: string
  user: string
  status: string
  designation: string
  department: string
  branch: string
  email: string
  phone: string
  joined: string
  manager: { id: string; name: string; designation: string; user: string } | null
  approval_chain: { code: string; label: string }[]
  positions: PositionOption[]
  can_edit: boolean
  is_self: boolean
}

export interface ProfileEdit {
  employee_name: string
  designation: string
  cell_number: string
}

/** Lỗi nhập ở FE (server kiểm lại và là nguồn chân lý). null nếu hợp lệ. */
export function profileError(f: ProfileEdit): string | null {
  if (f.employee_name.trim() === '') return 'Họ tên không được để trống.'
  if (f.designation.trim() === '') return 'Chọn chức danh.'
  const phone = f.cell_number.trim()
  if (phone !== '' && !/^\+?[0-9][0-9 .-]{7,14}$/.test(phone)) return 'Số điện thoại không hợp lệ.'
  return null
}

/** Vị trí đang dùng để tính quyền: nếu có vị trí được chọn thì là nó, không thì hợp tất cả. */
export function positionSummary(opts: readonly PositionOption[]): string {
  const act = opts.find((o) => o.active)
  if (act) return `Đang dùng vị trí ${act.designation}`
  return opts.length > 1 ? `Đang dùng hợp quyền của ${opts.length} vị trí` : opts[0] ? `Vị trí ${opts[0].designation}` : 'Chưa có vị trí'
}

export const fetchMyProfile = (): Promise<Profile> => callRead<Profile>(p('my_profile'), {})
export const fetchProfile = (employee: string): Promise<Profile> => callRead<Profile>(p('employee_profile'), { employee })
export const saveProfile = (employee: string, f: ProfileEdit): Promise<{ changed: string[] }> =>
  callMethod<{ changed: string[] }>(p('update_employee_profile'), { employee, ...f })
export const switchPosition = (designation: string): Promise<{ active: string }> => callMethod<{ active: string }>(p('switch_position'), { designation })
export const assignPosition = (employee: string, designation: string, remove = false): Promise<{ id: string }> =>
  callMethod<{ id: string }>(p('assign_position'), { employee, designation, remove: remove ? 1 : 0 })
export async function fetchDesignations(): Promise<string[]> {
  const rows = await listDocs<Record<string, unknown>>('Designation', {}, { limit: 200 })
  return rows.map((r) => String(r['name'])).sort()
}
