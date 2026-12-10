import { parseDec } from '../../core/money'
import type { AdjustKind, Customer, InvoiceAction, InvoiceStatus, LineInput, TaxStatus } from './types'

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

/** Nhãn hiển thị cho hành động trong nhật ký (`issue`, `tax_adjust`...). */
export function logActionLabel(action: string): string {
  const base = action.startsWith('tax_') ? action.slice(4) : action
  return (ACTIONS as readonly string[]).includes(base) ? ACTION_LABEL[base as InvoiceAction] : action
}

export const STATUS_LABEL: Readonly<Record<InvoiceStatus, string>> = {
  DRAFT: 'Nháp',
  ISSUED: 'Đã phát hành',
  ADJUSTED: 'Đã điều chỉnh',
  REPLACED: 'Đã thay thế',
  CANCELLED: 'Đã hủy',
  ERROR: 'Lỗi phát hành',
}

export const STATUS_TONE: Readonly<Record<InvoiceStatus, 'neutral' | 'info' | 'success' | 'warning' | 'danger'>> = {
  DRAFT: 'neutral',
  ISSUED: 'success',
  ADJUSTED: 'info',
  REPLACED: 'neutral',
  CANCELLED: 'neutral',
  ERROR: 'danger',
}

export const TAX_LABEL: Readonly<Record<TaxStatus, string>> = {
  '': 'Chưa gửi CQT',
  PENDING: 'Chờ gửi CQT',
  SENT: 'Đã gửi CQT',
  ACCEPTED: 'CQT tiếp nhận',
  REJECTED: 'CQT từ chối',
}
export const TAX_TONE: Readonly<Record<TaxStatus, 'neutral' | 'info' | 'success' | 'warning' | 'danger'>> = {
  '': 'neutral',
  PENDING: 'warning',
  SENT: 'info',
  ACCEPTED: 'success',
  REJECTED: 'danger',
}

export const ADJUST_LABEL: Readonly<Record<AdjustKind, string>> = {
  INCREASE: 'Điều chỉnh tăng',
  DECREASE: 'Điều chỉnh giảm',
  INFO: 'Điều chỉnh thông tin',
}

export const VAT_RATES = ['0', '5', '8', '10'] as const

/** Hủy cần lý do và ngày hủy (errAnnouceReason, cancelDate). */
export function validateCancel(reason: string, cancelDate: string): string | null {
  if (reason.trim() === '') return 'Bắt buộc nhập lý do hủy.'
  if (!/^\d{4}-\d{2}-\d{2}$/.test(cancelDate)) return 'Ngày hủy phải có dạng YYYY-MM-DD.'
  return null
}

/** Hủy hóa đơn đã phát hành còn cần số biên bản thỏa thuận hủy giữa hai bên. */
export function validateCancelWithMinutes(reason: string, cancelDate: string, agreementNo: string): string | null {
  const base = validateCancel(reason, cancelDate)
  if (base !== null) return base
  return agreementNo.trim() === '' ? 'Bắt buộc nhập số biên bản thỏa thuận hủy.' : null
}

export function statusText(raw: string): string {
  return raw in STATUS_LABEL ? STATUS_LABEL[raw as InvoiceStatus] : raw
}

export function isTerminal(status: InvoiceStatus): boolean {
  return status === 'REPLACED' || status === 'CANCELLED'
}

// ---- Tính tiền (BigInt, khớp backend `document.natural_total`: làm tròn VND HALF_UP từng dòng) ----

const pow10 = (k: number): bigint => 10n ** BigInt(k)

function divRound(num: bigint, den: bigint): bigint {
  const q = num / den
  return (num % den) * 2n >= den ? q + 1n : q
}

interface LineMath {
  net: bigint
  tax: bigint
}

export function lineMath(l: LineInput): LineMath | null {
  const qty = parseDec(l.qty)
  const price = parseDec(l.net_rate)
  const vat = parseDec(l.vat_rate)
  if (qty === null || price === null || vat === null || qty.n <= 0n || price.n < 0n || vat.n < 0n || vat.s > 0) return null
  const net = divRound(qty.n * price.n, pow10(qty.s + price.s))
  return { net, tax: divRound(net * vat.n, 100n) }
}

interface Totals {
  net: bigint
  tax: bigint
  grand: bigint
}

export function totalsOf(lines: readonly LineInput[]): Totals | null {
  let net = 0n
  let tax = 0n
  for (const l of lines) {
    const m = lineMath(l)
    if (m === null) return null
    net += m.net
    tax += m.tax
  }
  return { net, tax, grand: net + tax }
}

/** Định dạng số nguyên VND có dấu chấm ngăn nghìn (BigInt, không float). */
export function vnd(n: bigint): string {
  const neg = n < 0n
  const s = (neg ? -n : n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')
  return `${neg ? '-' : ''}${s} đ`
}

/** Loại điều chỉnh suy ra từ thay đổi tổng thanh toán (khớp `adjustment.classify`); null = không có gì đổi. */
export function classifyAdjustment(oldGrand: bigint, newGrand: bigint, sameLines: boolean, sameInfo: boolean): AdjustKind | null {
  if (newGrand > oldGrand) return 'INCREASE'
  if (newGrand < oldGrand) return 'DECREASE'
  return sameLines && sameInfo ? null : 'INFO'
}

const TAX_CODE = /^\d{10}(-\d{3})?$/
export const validTaxCode = (code: string): boolean => code.trim() === '' || TAX_CODE.test(code.trim())

interface DocumentErrors {
  customer?: string
  taxCode?: string
  email?: string
  lines?: string
}

export function validateDocument(c: Customer, lines: readonly LineInput[]): DocumentErrors {
  const e: DocumentErrors = {}
  if (c.name.trim() === '') e.customer = 'Nhập tên người mua.'
  if (!validTaxCode(c.tax_code)) e.taxCode = 'Mã số thuế gồm 10 số, hoặc 10 số + - + 3 số.'
  if (c.email.trim() !== '' && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(c.email.trim())) e.email = 'Email chưa đúng định dạng.'
  if (lines.length === 0) e.lines = 'Cần ít nhất một dòng hàng.'
  else if (lines.some((l) => l.name.trim() === '' || lineMath(l) === null)) e.lines = 'Mỗi dòng cần tên, số lượng > 0, đơn giá >= 0 và thuế suất 0, 5, 8 hoặc 10.'
  return e
}

export const emptyLine = (): LineInput => ({ name: '', qty: '1', net_rate: '', vat_rate: '8' })
export const emptyCustomer = (): Customer => ({ name: '', tax_code: '', address: '', email: '' })

export function sameCustomer(a: Customer, b: Customer): boolean {
  return a.name.trim() === b.name.trim() && a.tax_code.trim() === b.tax_code.trim() && a.address.trim() === b.address.trim() && a.email.trim() === b.email.trim()
}

export function sameLines(a: readonly LineInput[], b: readonly LineInput[]): boolean {
  if (a.length !== b.length) return false
  return a.every((x, i) => {
    const y = b[i]
    if (y === undefined) return false
    const eq = (p: string, q: string): boolean => {
      const u = parseDec(p)
      const v = parseDec(q)
      return u !== null && v !== null ? u.n * pow10(Math.max(u.s, v.s) - u.s) === v.n * pow10(Math.max(u.s, v.s) - v.s) : p.trim() === q.trim()
    }
    return x.name.trim() === y.name.trim() && eq(x.qty, y.qty) && eq(x.net_rate, y.net_rate) && eq(x.vat_rate, y.vat_rate)
  })
}
