import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'

const p = (fn: string): string => methodPath('mod_treasury', `handover.${fn}`)

export interface HandoverRow {
  name: string
  warehouse: string
  owner_party: string
  keeper: string
  receiver: string
  total: string
  ship_advance: string
  net_amount: string
  status: 'PENDING' | 'CONFIRMED' | 'CANCELLED'
  photo_ref: string
  note: string
  confirmed_at: string
  creation: string
}
export interface OwnerTotals {
  owner_party: string
  pending: string
  confirmed: string
  advance: string
}
export interface HandoverOptions {
  owners: string[]
  receivers: { value: string; label: string }[]
}
export interface HandoverItemInput {
  job: string
  amount: string
}

export const handoverList = (status = ''): Promise<{ items: HandoverRow[]; by_owner: OwnerTotals[] }> => callRead(p('handover_list'), { status })
export const handoverOptions = (): Promise<HandoverOptions> => callRead(p('handover_options'))
export const handoverCreate = (a: {
  warehouse: string
  owner_party: string
  items: HandoverItemInput[]
  ship_advance: string
  receiver: string
  note: string
}): Promise<{ name: string; net_amount: string }> => callMethod(p('handover_create'), { ...a, items: JSON.stringify(a.items) })
export const handoverConfirm = (name: string, photoRef: string): Promise<{ name: string; status: string }> => callMethod(p('handover_confirm'), { name, photo_ref: photoRef })
export const handoverCancel = (name: string): Promise<{ name: string; status: string }> => callMethod(p('handover_cancel'), { name })

export const HANDOVER_STATUS: Readonly<Record<HandoverRow['status'], { label: string; tone: 'warning' | 'success' | 'neutral' }>> = {
  PENDING: { label: 'Chờ xác nhận', tone: 'warning' },
  CONFIRMED: { label: 'Đã xác nhận', tone: 'success' },
  CANCELLED: { label: 'Đã huỷ', tone: 'neutral' },
}

/** Tổng các khoản (chuỗi số nguyên VND) mà không dùng float; khoản rỗng/hỏng tính 0. */
export function sumAmounts(items: readonly HandoverItemInput[]): string {
  let t = 0n
  for (const i of items) t += /^\d+$/.test(i.amount) ? BigInt(i.amount) : 0n
  return t.toString()
}

/** Lỗi nhập phiếu bàn giao trước khi gửi server (server vẫn kiểm lại). */
export function handoverProblem(f: { owner: string; receiver: string; items: readonly HandoverItemInput[]; advance: string }): string | null {
  if (f.owner === '') return 'Chọn chủ hàng.'
  if (f.receiver === '') return 'Chọn người nhận.'
  const jobs = f.items.map((i) => i.job.trim())
  if (f.items.length === 0 || f.items.some((i, k) => jobs[k] === '' || !/^[1-9]\d*$/.test(i.amount))) return 'Mỗi khoản cần mã công việc và số tiền lớn hơn 0.'
  if (new Set(jobs).size !== jobs.length) return 'Mã công việc bị trùng.'
  const adv = /^\d+$/.test(f.advance) ? BigInt(f.advance) : f.advance === '' ? 0n : -1n
  if (adv < 0n || adv > BigInt(sumAmounts(f.items))) return 'Phí ship ứng phải từ 0 đến tổng bàn giao.'
  return null
}
