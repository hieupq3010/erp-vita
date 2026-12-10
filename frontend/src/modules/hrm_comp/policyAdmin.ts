/** Logic thuần của màn Soạn & theo dõi chính sách (kiểm tra form, nhãn, tỷ lệ đọc). Server vẫn là nơi chốt. */
import { htmlToText } from '../../core/sanitizeHtml'
import type { PolicyOverview, PolicyStatus } from './types'

export interface PolicyDraftForm {
  code: string
  title: string
  body: string
  positions: string[]
}

const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$/

/** `forPublish`: phát hành đòi hỏi đủ tiêu đề, nội dung và ít nhất một vị trí áp dụng (khớp `domain/policy.publish`). */
export function validateDraft(f: PolicyDraftForm, opts: { isNew: boolean; forPublish: boolean }): Record<string, string> {
  const e: Record<string, string> = {}
  if (opts.isNew && !CODE_RE.test(f.code.trim())) e['code'] = 'Mã gồm chữ, số, . _ - (tối đa 60 ký tự, không dấu cách).'
  if (f.title.trim() === '') e['title'] = 'Nhập tiêu đề.'
  if (f.title.trim().length > 140) e['title'] = 'Tiêu đề tối đa 140 ký tự.'
  if (htmlToText(f.body) === '') e['body'] = 'Nhập nội dung chính sách.'
  if (opts.forPublish && f.positions.length === 0) e['positions'] = 'Chọn ít nhất một vị trí phải đọc.'
  return e
}

export function readLabel(p: Pick<PolicyOverview, 'required' | 'read' | 'percent_read'>): string {
  if (p.required === null || p.read === null) return '—'
  if (p.required === 0) return 'Chưa có người phải đọc'
  return `${p.read}/${p.required} (${p.percent_read ?? 0}%)`
}

export const nextVersionOf = (p: Pick<PolicyOverview, 'latest_version'>): number => p.latest_version + 1

export function statusTone(s: PolicyStatus): 'info' | 'success' | 'neutral' {
  return s === 'PUBLISHED' ? 'success' : s === 'DRAFT' ? 'info' : 'neutral'
}

export type PolicyFilter = 'all' | 'effective' | 'draft' | 'unread'

export function filterPolicies(rows: readonly PolicyOverview[], filter: PolicyFilter, q: string): PolicyOverview[] {
  const needle = q.trim().toLowerCase()
  return rows.filter((r) => {
    if (needle !== '' && !`${r.policy_code} ${r.title}`.toLowerCase().includes(needle)) return false
    if (filter === 'effective') return r.current_version !== null
    if (filter === 'draft') return r.draft_version !== null
    if (filter === 'unread') return r.required !== null && r.read !== null && r.read < r.required
    return true
  })
}
