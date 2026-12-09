export interface KbItem {
  name: string
  title: string
  answer: string
  category: string
}

export interface KbPage {
  items: KbItem[]
  total: number
  page: number
  page_size: number
  disclaimer: string
}

export interface GatewayRule {
  scope: string
  doctype: string
  actions: string[]
}
