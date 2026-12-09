import type { DocConfig } from '../../core/docConfig'
import { formatCell } from '../../core/format'

const LEAVE_TYPES = ['Phép năm', 'Việc riêng có lương', 'Không hưởng lương', 'Ốm đau', 'Thai sản', 'Khác']

function leaveArgs(form: Readonly<Record<string, string>>): Record<string, unknown> {
  return {
    leave_type: form['leave_type'] ?? '',
    from_date: form['from_date'] ?? '',
    to_date: form['to_date'] ?? '',
    from_half: form['from_half'] === '1' ? 1 : 0,
    to_half: form['to_half'] === '1' ? 1 : 0,
  }
}

/** mod_hrm: đơn nghỉ phép. Số ngày và quỹ phép do server tính; hàng duyệt đi qua mod_approvals (null-object nếu tắt). */
export const leaveConfig: DocConfig = {
  module: 'mod_hrm',
  slug: 'hrm-leave',
  basePath: '/vita/hrm/leave',
  title: 'Đơn nghỉ phép',
  singular: 'đơn nghỉ',
  doctype: 'Vita Leave Request',
  sources: [
    { id: 'mine', label: 'Của tôi', doctype: 'Vita Leave Request', mineField: 'owner', emptyText: 'Bạn chưa có đơn nghỉ nào.' },
    { id: 'all', label: 'Tất cả (theo phạm vi quyền)', doctype: 'Vita Leave Request', emptyText: 'Chưa có đơn nghỉ nào.' },
  ],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'employee', label: 'Nhân viên' },
    { key: 'leave_type', label: 'Loại nghỉ' },
    { key: 'from_date', label: 'Từ ngày', format: 'date' },
    { key: 'to_date', label: 'Đến ngày', format: 'date' },
    { key: 'days', label: 'Số ngày', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['Pending Approval', 'Approved', 'Rejected'],
  searchKeys: ['name', 'employee', 'leave_type'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'employee', label: 'Nhân viên' },
    { key: 'leave_type', label: 'Loại nghỉ' },
    { key: 'from_date', label: 'Từ ngày', format: 'date' },
    { key: 'to_date', label: 'Đến ngày', format: 'date' },
    { key: 'from_half', label: 'Nửa ngày đầu', format: 'bool' },
    { key: 'to_half', label: 'Nửa ngày cuối', format: 'bool' },
    { key: 'days', label: 'Số ngày', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  lines: null,
  titleKey: 'leave_type',
  create: {
    method: 'hrm.request_leave',
    submitLabel: 'Gửi đơn nghỉ',
    fields: [
      { key: 'leave_type', label: 'Loại nghỉ', type: 'select', required: true, options: LEAVE_TYPES.map((t) => ({ value: t, label: t })) },
      { key: 'from_date', label: 'Từ ngày', type: 'date', required: true },
      { key: 'to_date', label: 'Đến ngày', type: 'date', required: true },
      { key: 'from_half', label: 'Chỉ nghỉ nửa ngày đầu', type: 'check' },
      { key: 'to_half', label: 'Chỉ nghỉ nửa ngày cuối', type: 'check' },
    ],
    lines: null,
    validate: (f) => {
      const e: Record<string, string> = {}
      if (!f['leave_type']) e['leave_type'] = 'Chọn loại nghỉ'
      if (!f['from_date']) e['from_date'] = 'Chọn ngày bắt đầu'
      if (!f['to_date']) e['to_date'] = 'Chọn ngày kết thúc'
      else if (f['from_date'] && f['to_date'] < f['from_date']) e['to_date'] = 'Ngày kết thúc không được trước ngày bắt đầu'
      return e
    },
    buildArgs: (form) => leaveArgs(form),
    simulate: {
      method: 'hrm.simulate_leave_request',
      format: (r) => [
        `Số ngày nghỉ: ${formatCell(r['days'], 'number')}`,
        `Phép còn lại sau khi nghỉ: ${formatCell(r['remaining_after'], 'number')}`,
        ...(Array.isArray(r['chain']) && r['chain'].length > 0 ? [`Chuỗi duyệt: ${(r['chain'] as unknown[]).map(String).join(' > ')}`] : []),
      ],
    },
  },
  actions: [
    { id: 'approve', label: 'Duyệt đơn', perm: 'approve', statuses: ['Pending Approval'], tone: 'primary', method: 'hrm.decide_leave', args: (d) => ({ name: String(d['name']), approve: 1 }), successMessage: 'Đã duyệt đơn nghỉ' },
    { id: 'reject', label: 'Từ chối đơn', perm: 'approve', statuses: ['Pending Approval'], tone: 'danger', method: 'hrm.decide_leave', args: (d) => ({ name: String(d['name']), approve: 0 }), confirm: 'Từ chối đơn nghỉ này?', successMessage: 'Đã từ chối đơn nghỉ' },
    { id: 'cancel', label: 'Huỷ đơn', perm: 'cancel', statuses: ['Pending Approval', 'Approved'], tone: 'neutral', method: 'hrm.cancel_leave', confirm: 'Huỷ đơn nghỉ và hoàn lại phép? Đơn chuyển sang trạng thái Bị từ chối.', successMessage: 'Đã huỷ đơn nghỉ' },
  ],
  linkedApproval: false,
  extraLinks: [{ to: '/vita/hrm', label: 'Ngày làm việc của tôi', perm: 'read' }],
}
