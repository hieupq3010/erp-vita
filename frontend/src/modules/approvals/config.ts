import { APPROVAL_ACTIONS } from '../../core/approval'
import type { DocConfig } from '../../core/docConfig'

/** mod_approvals: hàng đợi "Chờ tôi duyệt", yêu cầu của tôi, chi tiết phiếu (ApprovalActionBar), ủy quyền T5. */
export const approvalsConfig: DocConfig = {
  module: 'mod_approvals',
  slug: 'approvals',
  peek: true,
  basePath: '/vita/approvals',
  title: 'Phê duyệt',
  singular: 'phiếu duyệt',
  doctype: 'Vita Approval Request',
  sources: [
    { id: 'queue', label: 'Chờ tôi duyệt', method: 'endpoints.my_queue', emptyText: 'Không có phiếu nào đang chờ bạn duyệt.' },
    { id: 'mine', label: 'Yêu cầu của tôi', doctype: 'Vita Approval Request', mineField: 'requester', emptyText: 'Bạn chưa gửi yêu cầu duyệt nào.' },
  ],
  columns: [
    { key: 'name', label: 'Mã phiếu' },
    { key: 'ref_name', label: 'Chứng từ' },
    { key: 'requester', label: 'Người tạo' },
    { key: 'amount', label: 'Giá trị', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'sla_deadline', label: 'Hạn SLA', format: 'datetime' },
  ],
  statusFilters: ['PENDING', 'PENDING_CEO_T5', 'APPROVED', 'REJECTED'],
  searchKeys: ['name', 'ref_name', 'requester'],
  fields: [
    { key: 'name', label: 'Mã phiếu' },
    { key: 'ref_doctype', label: 'Loại chứng từ' },
    { key: 'ref_name', label: 'Chứng từ' },
    { key: 'requester', label: 'Người tạo' },
    { key: 'amount', label: 'Giá trị', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'sla_deadline', label: 'Hạn SLA', format: 'datetime' },
  ],
  lines: null,
  create: null,
  actions: APPROVAL_ACTIONS,
  linkedApproval: false,
  isApproval: true,
  extraLinks: [{ to: '/vita/approvals/delegation', label: 'Ủy quyền', perm: 'create' }],
}
