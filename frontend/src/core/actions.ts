import { can, type Bootstrap } from './access'

export type ActionTone = 'primary' | 'danger' | 'neutral'

/** Khai báo một nút hành động của chứng từ. Quyền thật luôn do server kiểm; đây chỉ phản chiếu. */
export interface ActionDef {
  readonly id: string
  readonly label: string
  /** Action trong Vita Position Role Matrix (read, create, write, submit, cancel, approve, ...). */
  readonly perm: string
  /** Trạng thái chứng từ mà nút được hiện. */
  readonly statuses: readonly string[]
  readonly tone?: ActionTone
  /** Cờ do server trả (ví dụ `can_act`): false thì ẩn nút. */
  readonly flag?: string
  /** Module khác module của chứng từ (ví dụ nút duyệt thuộc mod_approvals trên màn mua hàng). */
  readonly module?: string
  /** Đối tượng tác động: chứng từ đang xem hoặc phiếu duyệt liên kết. */
  readonly target?: 'doc' | 'approval'
  /** Hỏi xác nhận trước khi gọi, kèm nội dung (ví dụ nhắc giải phóng giữ chỗ tồn). */
  readonly confirm?: string
  readonly successMessage?: string
  /** Phương thức whitelisted ở backend (hậu tố sau `vita_erp.modules.<mod>.api.`). */
  readonly method?: string
  /** Tham số gọi phương thức; mặc định `{ name }`. Dùng khi backend nhận khoá khác (reserved_for, approve...). */
  readonly args?: (doc: Readonly<Record<string, unknown>>) => Record<string, unknown>
}

export function allowedActions(
  defs: readonly ActionDef[],
  b: Bootstrap | null,
  module: string,
  status: string,
  flags: Readonly<Record<string, boolean>> = {},
): ActionDef[] {
  if (b === null) return []
  return defs.filter((d) => {
    if (!can(b, d.module ?? module, d.perm)) return false
    if (!d.statuses.includes(status)) return false
    if (d.flag !== undefined && flags[d.flag] !== true) return false
    return true
  })
}

const T5_STATUS = 'PENDING_CEO_T5'

interface ApprovalProgress {
  readonly status: string
  readonly currentLevel: number
  readonly totalLevels: number
}

/** Chữ hiển thị cấp duyệt hiện tại; cấp cuối = T5 (CEO). */
export function pendingLevelText(p: ApprovalProgress): string {
  if (p.status === T5_STATUS) return `Đang chờ CEO (T5), cấp ${p.currentLevel + 1}/${p.totalLevels}`
  if (p.status === 'PENDING') return `Đang chờ duyệt cấp ${p.currentLevel + 1}/${p.totalLevels}`
  if (p.status === 'APPROVED') return 'Đã duyệt đủ các cấp'
  if (p.status === 'REJECTED') return 'Đã bị từ chối'
  return p.status
}

/** Nhắc SLA chỉ là lời nhắc: không bao giờ tự duyệt hay bỏ qua T5. */
export function t5ReminderText(status: string, slaDeadline: string | null, now: Date): string | null {
  if (status !== T5_STATUS) return null
  const overdue = slaDeadline !== null && new Date(slaDeadline.replace(' ', 'T')).getTime() < now.getTime()
  return overdue
    ? 'Đã quá hạn SLA. Hệ thống chỉ gửi nhắc cho CEO, không tự duyệt và không bỏ qua cấp T5.'
    : 'Chờ CEO duyệt ở cấp T5. Quá hạn SLA hệ thống chỉ nhắc, không tự duyệt.'
}

interface DelegationInput {
  readonly requester: string
  readonly delegate: string
  readonly validFrom: string
  readonly validTo: string
}

/** Phản chiếu kiểm tra của domain Delegation: delegate != người ủy quyền, khoảng thời gian không rỗng. */
export function validateDelegation(d: DelegationInput): Record<string, string> {
  const errs: Record<string, string> = {}
  if (d.delegate.trim() === '') errs['delegate'] = 'Chọn người được ủy quyền'
  else if (d.delegate.trim() === d.requester) errs['delegate'] = 'Không thể ủy quyền cho chính mình'
  if (d.validFrom === '') errs['validFrom'] = 'Chọn thời điểm bắt đầu'
  if (d.validTo === '') errs['validTo'] = 'Chọn thời điểm kết thúc'
  if (d.validFrom !== '' && d.validTo !== '' && d.validTo <= d.validFrom) {
    errs['validTo'] = 'Thời điểm kết thúc phải sau thời điểm bắt đầu'
  }
  return errs
}
