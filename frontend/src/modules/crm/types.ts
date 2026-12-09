export interface LeadRow {
  name: string
  lead_name: string
  company_name: string
  mobile_no: string
  email_id: string
  city: string
  source: string
  status: string
  lead_owner: string
  score: number
  band: 'HOT' | 'WARM' | 'COLD'
}

export interface Sla {
  days_in_stage: number
  max_days: number | null
  overdue: boolean
  days_over: number
}

export interface DealCard {
  name: string
  title: string
  customer: string
  stage: string
  stage_since: string | null
  /** Tiền luôn là chuỗi (không dùng float). */
  amount: string
  sales_person: string
  status: 'Open' | 'Won' | 'Lost'
  sla: Sla
  /** Các bước kéo tới được, do server tính từ cùng guard. */
  reachable: string[]
}

export interface DealColumn {
  stage: string
  probability: number
  max_days: number | null
  phase: string
  deals: DealCard[]
}

export interface DealBoard {
  pipeline: string
  columns: DealColumn[]
}

export interface DrinkCycle {
  thung_total: string
  days_per_thung: string
  next_date: string | null
  days_left: number | null
}

export interface TimelineItem {
  day: string
  kind: 'order' | 'conversation' | 'call' | 'ticket' | 'contract'
  ref: string
  title: string
}

export interface Customer360 {
  customer: string
  profile_score: number
  ltv: string
  aov: string
  order_count: number
  receivable: string
  open_tickets: number
  active_contracts: number
  cycle: DrinkCycle
  timeline: TimelineItem[]
  /** Nguồn có Port bật; nguồn không có thì ô tương ứng hiện "chưa kết nối". */
  sources_available: string[]
}

export interface ConvertOptions {
  with_deal: boolean
  pipeline: string
  force_create: boolean
  link_customer_id: string
  want_quotation: boolean
  want_contract: boolean
}

export interface DuplicateMatch {
  party_id: string
  reasons: string[]
}

export interface ConvertResult {
  status: 'CREATE' | 'ALREADY_CONVERTED' | 'DUPLICATES'
  duplicates: DuplicateMatch[]
  customer?: string
  deal?: string
}
