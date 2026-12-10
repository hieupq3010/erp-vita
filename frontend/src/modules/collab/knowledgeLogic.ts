import type { KbArticle, KbStatus } from './knowledgeApi'

export const KB_STATUS: Record<KbStatus, { label: string; tone: 'neutral' | 'info' | 'warning' | 'success' | 'danger' }> = {
  draft: { label: 'Nháp', tone: 'neutral' },
  pending_review: { label: 'Chờ duyệt', tone: 'warning' },
  published: { label: 'Đã xuất bản', tone: 'success' },
  rejected: { label: 'Bị từ chối', tone: 'danger' },
  archived: { label: 'Đã lưu trữ', tone: 'neutral' },
}

export const KB_ORDER: readonly KbStatus[] = ['published', 'pending_review', 'draft', 'rejected', 'archived']

interface KbActions {
  edit: boolean
  submit: boolean
  approve: boolean
  reject: boolean
  archive: boolean
  restore: boolean
  remove: boolean
}

/** Nút hiển thị cho một bài. Chỉ phản chiếu; máy chủ vẫn kiểm quyền và luật vòng đời. */
export function actionsFor(a: KbArticle, me: string, canReview: boolean, canWrite: boolean, canSubmit: boolean): KbActions {
  const mine = a.owner === me
  const independent = a.owner !== me && a.submitted_by !== me
  return {
    edit: canWrite && (mine || canReview) && a.status !== 'pending_review',
    submit: canSubmit && mine && (a.status === 'draft' || a.status === 'rejected'),
    approve: canReview && a.status === 'pending_review' && independent,
    reject: canReview && a.status === 'pending_review' && independent,
    archive: canReview && a.status === 'published',
    restore: canReview && a.status === 'archived',
    remove: (mine || canReview) && a.status !== 'published',
  }
}

export function audienceLabel(a: KbArticle): string {
  if (a.status !== 'published') return ''
  return a.is_public ? 'Công khai ra cổng khách' : 'Chỉ nội bộ'
}
