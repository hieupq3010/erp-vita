import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import { stringToCents } from '../../core/money'

const p = (fn: string): string => methodPath('mod_treasury', `payments.${fn}`)

export type VoucherStatus = 'DRAFT' | 'PENDING_APPROVAL' | 'PAID' | 'REJECTED' | 'CANCELLED'
export type ReceiptStatus = 'UNRECONCILED' | 'PARTIAL' | 'RECONCILED'
export type ResidualStatus = 'DEPOSIT' | 'SUSPENSE' | 'REFUNDED' | 'OTHER_INCOME'

export interface VoucherRow {
  name: string
  book: string
  payee: string
  category: string
  purpose: string
  amount: string
  status: VoucherStatus
  creator: string
  approver: string
  decision_note: string
  ship_reimbursed: boolean
  paid_at: string
  cash_entry: string
  creation: string
}
export interface VoucherList {
  items: VoucherRow[]
  summary: { pending_count: number; pending_amount: string; paid_count: number; paid_amount: string }
  threshold: string
}
export interface VoucherOptions {
  books: { value: string; label: string }[]
  threshold: string
}
export interface AllocationRow {
  name: string
  ref_doctype: 'Sales Order' | 'Sales Invoice'
  ref_name: string
  amount: string
}
export interface ReceiptRow {
  name: string
  book: string
  amount: string
  kind: string
  ref: string
  description: string
  posting_date: string
  allocated: string
  remaining: string
  status: ReceiptStatus
  residual_status: ResidualStatus | ''
  residual_note: string
  allocations: AllocationRow[]
}
export interface Candidate {
  ref_doctype: 'Sales Invoice'
  ref_name: string
  party: string
  total: string
  outstanding: string
}
export interface BankEvent {
  name: string
  provider: 'SEPAY' | 'CASSO' | 'CUSTOM'
  account_no: string
  amount: string
  content: string
  pay_code: string
  so_name: string
  book: string
  entry: string
  status: string
  txn_time: string
  creation: string
}
interface ReceiptState {
  entry: string
  allocated: string
  remaining: string
  status: ReceiptStatus
}

export const voucherList = (status = ''): Promise<VoucherList> => callRead(p('voucher_list'), { status })
export const voucherOptions = (): Promise<VoucherOptions> => callRead(p('voucher_options'))
export const voucherCreate = (a: { book: string; payee: string; amount: string; purpose: string; category: string; ship_reimbursed: boolean; idempotency_key: string }): Promise<{ name: string; status: VoucherStatus; duplicate: boolean }> =>
  callMethod(p('voucher_create'), a)
export const voucherSubmit = (name: string): Promise<{ name: string; status: VoucherStatus }> => callMethod(p('voucher_submit'), { name })
export const voucherDecide = (name: string, approve: boolean, note: string): Promise<{ name: string; status: VoucherStatus }> => callMethod(p('voucher_decide'), { name, approve, note })
export const voucherCancel = (name: string): Promise<{ name: string; status: VoucherStatus }> => callMethod(p('voucher_cancel'), { name })

export const receiptList = (book = '', status = ''): Promise<{ items: ReceiptRow[]; remaining_total: string }> => callRead(p('receipt_list'), { book, status })
export const receiptCandidates = (entry: string): Promise<Candidate[]> => callRead(p('receipt_candidates'), { entry })
export const receiptAllocate = (entry: string, ref_doctype: string, ref_name: string, amount: string): Promise<ReceiptState> => callMethod(p('receipt_allocate'), { entry, ref_doctype, ref_name, amount })
export const receiptUpdateAllocation = (name: string, amount: string): Promise<ReceiptState> => callMethod(p('receipt_update_allocation'), { name, amount })
export const receiptUnallocate = (name: string): Promise<ReceiptState> => callMethod(p('receipt_unallocate'), { name })
export const receiptHoldRemainder = (entry: string, residual_status: string, note: string): Promise<ReceiptState> => callMethod(p('receipt_hold_remainder'), { entry, residual_status, note })
export const receiptReleaseRemainder = (entry: string): Promise<ReceiptState> => callMethod(p('receipt_release_remainder'), { entry })
export const bankEventList = (limit = 100): Promise<BankEvent[]> => callRead(p('bank_event_list'), { limit })

export const WEBHOOK_PATHS = {
  sepay: `/api/method/${p('sepay_webhook')}`,
  casso: `/api/method/${p('casso_webhook')}`,
} as const

export const VOUCHER_STATUS: Readonly<Record<VoucherStatus, { label: string; tone: 'neutral' | 'warning' | 'success' | 'danger' }>> = {
  DRAFT: { label: 'Nháp', tone: 'neutral' },
  PENDING_APPROVAL: { label: 'Chờ duyệt', tone: 'warning' },
  PAID: { label: 'Đã chi', tone: 'success' },
  REJECTED: { label: 'Từ chối', tone: 'danger' },
  CANCELLED: { label: 'Đã huỷ', tone: 'neutral' },
}
export const RECEIPT_STATUS: Readonly<Record<ReceiptStatus, { label: string; tone: 'neutral' | 'warning' | 'success' }>> = {
  UNRECONCILED: { label: 'Chưa đối chiếu', tone: 'warning' },
  PARTIAL: { label: 'Đối chiếu một phần', tone: 'neutral' },
  RECONCILED: { label: 'Đã đối chiếu', tone: 'success' },
}
export const RESIDUAL_LABEL: Readonly<Record<ResidualStatus, string>> = {
  DEPOSIT: 'Giữ làm tiền cọc',
  SUSPENSE: 'Treo chờ xử lý',
  REFUNDED: 'Đã hoàn khách',
  OTHER_INCOME: 'Thu nhập khác',
}
export const RESIDUAL_OPTIONS = (Object.keys(RESIDUAL_LABEL) as ResidualStatus[]).map((value) => ({ value, label: RESIDUAL_LABEL[value] }))

/** Phần nguyên (đồng) của chuỗi tiền do server trả ("1850000.0" -> "1850000"); sai định dạng -> "". */
export function wholeVnd(value: string): string {
  const c = stringToCents(value)
  if (c === null || c < 0n) return ''
  return (c / 100n).toString()
}

/** Lý do chưa lập được phiếu chi; null = hợp lệ. Số tiền là chuỗi số nguyên đồng. */
export function voucherProblem(a: { book: string; payee: string; amount: string }): string | null {
  if (a.book === '') return 'Chọn sổ quỹ chi.'
  if (a.payee.trim() === '') return 'Nhập người nhận.'
  if (!/^\d+$/.test(a.amount) || BigInt(a.amount) <= 0n) return 'Nhập số tiền lớn hơn 0.'
  return null
}

/** Lý do chưa đối chiếu được: số tiền nguyên > 0, không vượt phần còn lại (dung sai 1đ như server). */
export function allocationProblem(a: { ref: string; amount: string; remaining: string }): string | null {
  if (a.ref.trim() === '') return 'Chọn hoặc nhập chứng từ cần đối chiếu.'
  if (!/^\d+$/.test(a.amount) || BigInt(a.amount) <= 0n) return 'Nhập số tiền lớn hơn 0.'
  const rest = wholeVnd(a.remaining)
  if (rest !== '' && BigInt(a.amount) > BigInt(rest) + 1n) return 'Số tiền vượt phần còn lại của phiếu thu.'
  return null
}
