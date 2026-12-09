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
