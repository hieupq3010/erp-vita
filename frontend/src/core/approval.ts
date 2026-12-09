import type { ActionDef } from './actions'

interface FlowInfo {
  readonly requester: string
  readonly current: number
  readonly status: string
  readonly levels: readonly { readonly approvers: readonly string[] }[]
  readonly approvals: readonly (readonly string[])[]
}

interface AuditRow {
  readonly actor: string
  readonly acted_for: string
  readonly approve: boolean
  readonly at: string
  readonly via_delegation: boolean
}

export function parseFlow(text: unknown): FlowInfo | null {
  try {
    const d = JSON.parse(String(text)) as FlowInfo
    return Array.isArray(d.levels) && Array.isArray(d.approvals) ? d : null
  } catch {
    return null
  }
}

export function parseAudit(text: unknown): AuditRow[] {
  try {
    const d = JSON.parse(String(text ?? '[]')) as AuditRow[]
    return Array.isArray(d) ? d : []
  } catch {
    return []
  }
}

/**
 * Cờ hiển thị cho nút duyệt (mirror domain engine; ủy quyền do server quyết nên FE không đoán).
 * Người tạo không bao giờ duyệt chính chứng từ của mình.
 */
export function approvalFlags(flow: FlowInfo | null, status: string, user: string): { can_act: boolean; is_requester: boolean } {
  if (flow === null) return { can_act: false, is_requester: false }
  const is_requester = flow.requester === user
  const open = status === 'PENDING' || status === 'PENDING_CEO_T5'
  const level = flow.levels[flow.current]
  const already = flow.approvals.some((s) => s.includes(user))
  return { can_act: open && !is_requester && !already && level?.approvers.includes(user) === true, is_requester }
}

/** Nút duyệt/từ chối trên phiếu duyệt; thuộc mod_approvals, cần action `approve`. */
export const APPROVAL_ACTIONS: readonly ActionDef[] = [
  { id: 'approve', label: 'Duyệt', perm: 'approve', module: 'mod_approvals', target: 'approval', statuses: ['PENDING', 'PENDING_CEO_T5'], flag: 'can_act', tone: 'primary', method: 'endpoints.approve', successMessage: 'Đã duyệt' },
  { id: 'reject', label: 'Từ chối', perm: 'approve', module: 'mod_approvals', target: 'approval', statuses: ['PENDING', 'PENDING_CEO_T5'], flag: 'can_act', tone: 'danger', method: 'endpoints.reject', confirm: 'Từ chối phiếu duyệt này? Chứng từ gốc sẽ chuyển sang Bị từ chối.', successMessage: 'Đã từ chối' },
]
