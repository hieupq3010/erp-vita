import type { Channel, ConvFilter, ConvStatus, Conversation } from './types'

export const CHANNELS: readonly Channel[] = ['zalo', 'facebook', 'fb_ads', 'webchat', 'telephony']

const STATUS_LABEL: Record<ConvStatus, string> = {
  OPEN: 'Mở',
  WAITING_CUSTOMER: 'Chờ khách',
  DONE: 'Đã xong',
}

const CHANNEL_LABEL: Record<Channel, string> = {
  zalo: 'Zalo OA',
  facebook: 'Facebook',
  fb_ads: 'Facebook Ads',
  webchat: 'Webchat',
  telephony: 'Tổng đài',
}

export const statusLabel = (s: ConvStatus): string => STATUS_LABEL[s]
export const channelLabel = (c: Channel): string => CHANNEL_LABEL[c]

/** Kênh bật lẻ theo sub_feature: tắt thì ẩn khỏi bộ lọc và không nhận tin. */
export function enabledChannels(flags: Readonly<Record<string, boolean>>): Channel[] {
  return CHANNELS.filter((c) => flags[c] !== false)
}

export function unreadTotal(items: readonly Conversation[]): number {
  return items.reduce((sum, c) => sum + Math.max(0, c.unread), 0)
}

/** Che SĐT khi hiển thị danh sách: giữ 3 số cuối. */
export function maskPhone(phone: string): string {
  const d = phone.replace(/\D/g, '')
  if (d.length < 6) return ''
  return `${'*'.repeat(d.length - 3)}${d.slice(-3)}`
}

export function filterConversations(items: readonly Conversation[], f: ConvFilter, enabled: readonly Channel[]): Conversation[] {
  const q = f.query.trim().toLowerCase()
  return items
    .filter((c) => enabled.includes(c.channel))
    .filter((c) => f.status === 'ALL' || c.status === f.status)
    .filter((c) => f.channel === 'ALL' || c.channel === f.channel)
    .filter((c) => q === '' || c.contact_name.toLowerCase().includes(q) || c.phone.includes(q))
    .sort((a, b) => b.unread - a.unread)
}

type Tone = 'neutral' | 'info' | 'warning' | 'success' | 'danger'
const STATUS_TONE: Record<ConvStatus, Tone> = { OPEN: 'info', WAITING_CUSTOMER: 'warning', DONE: 'success' }
export const statusTone = (s: ConvStatus): Tone => STATUS_TONE[s]

/** "vừa xong", "5 phút", "3 giờ", "2 ngày" tính từ `iso` đến `now`; không đọc được thì rỗng. */
export function ago(iso: string, now: Date = new Date()): string {
  const t = Date.parse(iso.replace(' ', 'T'))
  if (Number.isNaN(t)) return ''
  const min = Math.max(0, Math.floor((now.getTime() - t) / 60000))
  if (min < 1) return 'vừa xong'
  if (min < 60) return `${min} phút`
  if (min < 1440) return `${Math.floor(min / 60)} giờ`
  return `${Math.floor(min / 1440)} ngày`
}

/** Số tiền VND hợp lệ để tạo link thanh toán: số nguyên dương, tối đa 100 tỷ. */
export function validAmount(raw: string): boolean {
  const t = raw.trim()
  return /^\d{1,12}$/.test(t) && Number(t) > 0 && Number(t) <= 100_000_000_000
}

const PAYMENT_NOT_CONFIGURED = 'ERR_OMNI_PAYMENT_NOT_CONFIGURED'
const INTEGRATION_NOT_CONFIGURED = 'ERR_INTEGRATION_NOT_CONFIGURED'

/** Thông báo trung thực khi cổng/kênh chưa cấu hình (thay vì mã lỗi thô). */
export function notConfiguredText(code: string): string | null {
  if (code === PAYMENT_NOT_CONFIGURED) return 'Chưa cấu hình cổng thanh toán (PayOS). Nhờ quản trị bật module Quỹ và nhập khoá PayOS trong Cài đặt tích hợp.'
  if (code === INTEGRATION_NOT_CONFIGURED) return 'Kênh/dịch vụ này chưa được cấu hình khoá kết nối. Nhờ quản trị nhập khoá trong Cài đặt tích hợp.'
  return null
}

/** Dòng tin cho chat: IN bên trái, OUT bên phải. */
export const isOutbound = (d: 'IN' | 'OUT'): boolean => d === 'OUT'

export function fmtVnd(raw: string | number): string {
  const n = Number(raw)
  return Number.isFinite(n) ? `${Math.round(n).toLocaleString('vi-VN')} ₫` : '—'
}
