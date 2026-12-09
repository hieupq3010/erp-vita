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
