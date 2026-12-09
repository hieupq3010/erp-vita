import type { DocConfig } from '../../core/docConfig'
import { parseDec } from '../../core/money'

/** mod_contracts: vòng đời Draft -> Active -> Expired/Terminated, kèm badge hạn hợp đồng. */
export const contractsConfig: DocConfig = {
  module: 'mod_contracts',
  slug: 'contracts',
  peek: true,
  basePath: '/vita/contracts',
  title: 'Hợp đồng',
  singular: 'hợp đồng',
  doctype: 'Vita Contract',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Contract', emptyText: 'Chưa có hợp đồng nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'title', label: 'Tên hợp đồng' },
    { key: 'party', label: 'Đối tác' },
    { key: 'value', label: 'Giá trị', format: 'money' },
    { key: 'end_date', label: 'Ngày kết thúc', format: 'date' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'expiry', label: 'Hạn', format: 'expiry' },
  ],
  statusFilters: ['Draft', 'Active', 'Expired', 'Terminated'],
  searchKeys: ['name', 'title', 'party'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'party', label: 'Đối tác' },
    { key: 'value', label: 'Giá trị', format: 'money' },
    { key: 'start_date', label: 'Ngày bắt đầu', format: 'date' },
    { key: 'end_date', label: 'Ngày kết thúc', format: 'date' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'expiry', label: 'Hạn', format: 'expiry' },
  ],
  lines: null,
  create: {
    method: 'endpoints.create_contract',
    fields: [
      { key: 'title', label: 'Tên hợp đồng', type: 'text', required: true },
      { key: 'party', label: 'Đối tác', type: 'text', required: true },
      { key: 'value', label: 'Giá trị (VND)', type: 'decimal', required: true },
      { key: 'start_date', label: 'Ngày bắt đầu', type: 'date', required: true },
      { key: 'end_date', label: 'Ngày kết thúc', type: 'date', hint: 'Để trống nếu hợp đồng không thời hạn.' },
    ],
    lines: null,
    validate: (form) => {
      const e: Record<string, string> = {}
      const v = parseDec(form['value'] ?? '')
      if ((form['value'] ?? '') !== '' && (v === null || v.n < 0n)) e['value'] = 'Giá trị phải là số không âm'
      const s = form['start_date'] ?? ''
      const en = form['end_date'] ?? ''
      if (s !== '' && en !== '' && en < s) e['end_date'] = 'Ngày kết thúc không được trước ngày bắt đầu'
      return e
    },
    buildArgs: (form) => ({
      title: form['title'] ?? '',
      party: form['party'] ?? '',
      value: form['value'] ?? '',
      start_date: form['start_date'] ?? '',
      end_date: (form['end_date'] ?? '') === '' ? null : form['end_date'],
    }),
  },
  actions: [
    { id: 'activate', label: 'Kích hoạt', perm: 'write', statuses: ['Draft'], tone: 'primary', method: 'endpoints.activate_contract', successMessage: 'Hợp đồng đã có hiệu lực' },
    { id: 'terminate', label: 'Chấm dứt', perm: 'write', statuses: ['Active'], tone: 'danger', method: 'endpoints.terminate_contract', confirm: 'Chấm dứt hợp đồng đang hiệu lực? Không thể hoàn tác.', successMessage: 'Đã chấm dứt hợp đồng' },
  ],
  linkedApproval: false,
}
