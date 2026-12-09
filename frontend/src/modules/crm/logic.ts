/** Logic hiển thị thuần của CRM. Server vẫn là nơi quyết định; đây chỉ phản chiếu guard để tô vùng thả. */
import type { Customer360, DealCard, DealColumn, DrinkCycle, LeadRow } from './types'

export const LEAD_STATUSES = [
  'Lead',
  'Open',
  'Replied',
  'Opportunity',
  'Quotation',
  'Interested',
  'Lost Quotation',
  'Do Not Contact',
  'Converted',
] as const

export const LEAD_STATUS_LABEL: Readonly<Record<string, string>> = {
  Lead: 'Mới nhận',
  Open: 'Đang mở',
  Replied: 'Đã phản hồi',
  Opportunity: 'Có cơ hội',
  Quotation: 'Đã báo giá',
  Interested: 'Quan tâm',
  'Lost Quotation': 'Mất báo giá',
  'Do Not Contact': 'Không liên hệ',
  Converted: 'Đã chuyển đổi',
}

const CLOSED = new Set(['Converted', 'Do Not Contact', 'Lost Quotation'])

export function isOpenLead(status: string): boolean {
  return !CLOSED.has(status)
}

/** Lead: vào Converted chỉ qua nút chuyển đổi; Converted là trạng thái cuối. */
export function canDropLead(from: string, to: string): boolean {
  if (from === to) return false
  if (from === 'Converted') return false
  if (to === 'Converted') return false
  return (LEAD_STATUSES as readonly string[]).includes(to)
}

export function groupLeads(rows: readonly LeadRow[]): Record<string, LeadRow[]> {
  const out: Record<string, LeadRow[]> = {}
  for (const s of LEAD_STATUSES) out[s] = []
  for (const r of rows) (out[r.status] ??= []).push(r)
  return out
}

/** Bước đích kéo được: dựa trên `reachable` server trả; deal đã đóng không kéo được. */
export function canDropDeal(card: DealCard, to: string): boolean {
  return card.status === 'Open' && card.reachable.includes(to)
}

export function needsLostReason(to: string): boolean {
  return to === 'Thua'
}

export function slaLabel(card: DealCard): string {
  if (card.sla.max_days === null) return ''
  if (card.sla.overdue) return `Quá hạn ${card.sla.days_over} ngày`
  return `${card.sla.days_in_stage}/${card.sla.max_days} ngày`
}

export function slaTone(card: DealCard): 'ok' | 'late' | 'none' {
  if (card.sla.max_days === null) return 'none'
  return card.sla.overdue ? 'late' : 'ok'
}

/** Tổng giá trị cột: cộng bằng BigInt phần nguyên + phần thập phân tối đa 2 chữ số (không float). */
export function columnTotal(col: DealColumn): string {
  let cents = 0n
  for (const d of col.deals) {
    const m = /^(-?\d+)(?:\.(\d{1,2}))?\d*$/.exec(d.amount)
    if (!m) continue
    const frac = ((m[2] ?? '') + '00').slice(0, 2)
    cents += BigInt(m[1] ?? '0') * 100n + BigInt(frac)
  }
  const whole = cents / 100n
  const rest = (cents % 100n).toString().padStart(2, '0')
  return `${whole}.${rest}`
}

export function cycleText(c: DrinkCycle): string {
  if (c.next_date === null || c.days_left === null) return 'Chưa đủ dữ liệu'
  if (c.days_left < 0) return `Quá ${-c.days_left} ngày so với dự kiến (${c.next_date})`
  if (c.days_left === 0) return `Dự kiến đặt lại hôm nay (${c.next_date})`
  return `Còn ${c.days_left} ngày (${c.next_date})`
}

export function cycleTone(c: DrinkCycle): 'late' | 'soon' | 'ok' | 'none' {
  if (c.days_left === null) return 'none'
  if (c.days_left < 0) return 'late'
  return c.days_left <= 7 ? 'soon' : 'ok'
}

const SOURCE_LABEL: Readonly<Record<string, string>> = {
  orders: 'Đơn hàng',
  receivable: 'Công nợ',
  tickets: 'Ticket',
  contracts: 'Hợp đồng',
}

/** Nguồn chưa kết nối (module tắt -> null-object) để hiện "chưa kết nối" thay vì số 0 gây hiểu lầm. */
export function missingSources(c: Customer360): string[] {
  return Object.keys(SOURCE_LABEL)
    .filter((k) => !c.sources_available.includes(k))
    .map((k) => SOURCE_LABEL[k] ?? k)
}

export function profileTone(score: number): 'low' | 'mid' | 'high' {
  if (score >= 80) return 'high'
  return score >= 50 ? 'mid' : 'low'
}

export const PIPELINES = [
  'Bệnh viện - Thiết bị',
  'Bệnh viện - Vật tư tiêu hao',
  'Doanh nghiệp - OxyLife B2B',
  'Khách lẻ - OxyLife Home',
  'OxyLife cá nhân',
  'OxyLife Bệnh viện',
  'HBO / Thiết bị khác',
] as const
