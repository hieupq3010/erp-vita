/** Kiểu dùng chung cho Lot Inspector và nhập dòng rổ; số lượng luôn là chuỗi Decimal từ server. */
export type Light = 'GREEN' | 'YELLOW' | 'RED' | 'NONE'

interface LotReason {
  code: string
  text: string
}

export interface LotRow {
  lot: string
  expiry: string
  available: string
  co_status: string
  cq_status: string
  registration_number: string
  days_at_delivery: number
  months_at_delivery: string
  life_ratio: string
  eligible: boolean
  allocated: string
  reasons: LotReason[]
}

export interface LotExplain {
  simulated: boolean
  item: string
  qty: string
  reserved_qty: string
  shortage: string
  lots: LotRow[]
  requirement: { delivery_date: string; min_months: string; min_ratio: string; require_full_compliance: boolean }
}

export interface LineInput {
  participant: string
  participant_type: string
  commitment_status: string
  item: string
  qty: string
  fob_value: string
  weight_kg: string
  volume_cbm: string
}
