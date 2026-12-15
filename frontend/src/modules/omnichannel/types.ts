export type ConvStatus = 'OPEN' | 'WAITING_CUSTOMER' | 'DONE'
export type Channel = 'zalo' | 'facebook' | 'fb_ads' | 'webchat' | 'telephony'

export interface Conversation {
  name: string
  channel: Channel
  contact_name: string
  status: ConvStatus
  assigned_to: string
  unread: number
  phone: string
}

export interface ConvFilter {
  status: ConvStatus | 'ALL'
  channel: Channel | 'ALL'
  query: string
}

export interface InboxItem extends Conversation {
  modified: string
  last_text: string
  ad_id: string
  post_id: string
}

export interface InboxList {
  items: InboxItem[]
  counts: Record<ConvStatus, number>
  by_channel: Record<string, number>
}

export interface InboxQuery {
  status: ConvStatus | ''
  channel: Channel | ''
  mine: boolean
  hasPhone: boolean
  q: string
}

export interface ChatMsg {
  name: string
  direction: 'IN' | 'OUT'
  text: string
  creation: string
}

export interface ConversationDetail {
  name: string
  channel: Channel
  status: ConvStatus
  contact_name: string
  phone: string
  assigned_to: string
  referral_code: string
  ad_id: string
  post_id: string
  note: string
  lead: string
  messages: ChatMsg[]
}

export interface ContactPatch {
  contact_name?: string
  phone?: string
  referral_code?: string
  note?: string
}

export interface ChannelAccount {
  name: string
  channel: Channel
  account_id: string
  display_name: string
  enabled: boolean
  note: string
}

export interface ChannelStatus {
  channel: Channel
  enabled: boolean
  needs_keys: boolean
  configured: boolean
  missing: string[]
  accounts: ChannelAccount[]
}

export interface AdSpendInput {
  spend_date: string
  channel: Channel
  campaign_id: string
  campaign_name: string
  spend: string
  impressions: number
  clicks: number
  leads: number
  orders: number
  revenue: string
}

export interface AdSpendRow extends AdSpendInput {
  name: string
  source: 'MANUAL' | 'SYNC'
}

export interface CampaignTotal {
  channel: Channel
  campaign_id: string
  campaign_name: string
  spend: string
  impressions: number
  clicks: number
  leads: number
  orders: number
  revenue: string
  cir_pct: string | null
  cpl: string | null
}

export interface AdSpendReport {
  items: AdSpendRow[]
  campaigns: CampaignTotal[]
  total: { spend: string; revenue: string; cir_pct: string | null }
}

export interface FbPostRow {
  name: string
  post_id: string
  message: string
  created_time: string
  permalink: string
  topic: string
  synced_at: string
  conversations: number
}

export interface FbComment {
  id: string
  from_name: string
  message: string
  created_time: string
}
