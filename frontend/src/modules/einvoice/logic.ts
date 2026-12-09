import type { InvoiceAction, InvoiceStatus } from './types'

/** Phản chiếu state machine backend (lifecycle.TRANSITIONS); server vẫn là nguồn chân lý. */
const ALLOWED: Readonly<Record<InvoiceAction, readonly InvoiceStatus[]>> = {
  issue: ['DRAFT', 'ERROR'],
  adjust: ['ISSUED', 'ADJUSTED'],
  replace: ['ISSUED', 'ADJUSTED'],
  cancel: ['DRAFT', 'ISSUED', 'ADJUSTED', 'ERROR'],
}

export const ACTIONS: readonly InvoiceAction[] = ['issue', 'adjust', 'replace', 'cancel']

export function allowedActions(status: InvoiceStatus): InvoiceAction[] {
  return ACTIONS.filter((a) => ALLOWED[a].includes(status))
}

export const ACTION_LABEL: Readonly<Record<InvoiceAction, string>> = {
  issue: 'Phát hành',
  adjust: 'Điều chỉnh',
  replace: 'Thay thế',
  cancel: 'Hủy',
}

export const STATUS_LABEL: Readonly<Record<InvoiceStatus, string>> = {
  DRAFT: 'Nháp',
  ISSUED: 'Đã phát hành',
  ADJUSTED: 'Đã điều chỉnh',
  REPLACED: 'Đã thay thế',
  CANCELLED: 'Đã hủy',
  ERROR: 'Lỗi phát hành',
}

/** Hủy cần lý do và ngày hủy (errAnnouceReason, cancelDate). */
export function validateCancel(reason: string, cancelDate: string): string | null {
  if (reason.trim() === '') return 'Bắt buộc nhập lý do hủy.'
  if (!/^\d{4}-\d{2}-\d{2}$/.test(cancelDate)) return 'Ngày hủy phải có dạng YYYY-MM-DD.'
  return null
}

export function isTerminal(status: InvoiceStatus): boolean {
  return status === 'REPLACED' || status === 'CANCELLED'
}
