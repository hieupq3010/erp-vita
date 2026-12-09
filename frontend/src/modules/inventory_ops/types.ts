export type TransferState = 'DRAFT' | 'IN_TRANSIT' | 'RECEIVED' | 'CANCELLED'
export type WaveState = 'DRAFT' | 'RELEASED' | 'PICKING' | 'DONE' | 'CANCELLED'
export type StocktakeState = 'DRAFT' | 'COUNTING' | 'PENDING_APPROVAL' | 'APPROVED' | 'ADJUSTED' | 'CANCELLED'
export type JobStage = 'Cần soạn' | 'Đã soạn' | 'Chờ gửi' | 'Đang giao' | 'Hoàn tất' | 'Giao lỗi' | 'Hủy'
export type JobAction = 'pick_done' | 'ship' | 'resend' | 'delivered' | 'delivery_failed' | 'cancel'

/** Số lượng luôn là chuỗi thập phân (không dùng number để tránh sai số). */
export interface LotInfo {
  readonly lot: string
  readonly qty: string
  readonly expiry: string | null
}

export interface IssuePick {
  readonly lot: string
  readonly qty: string
}

export interface IssueSimResult {
  readonly simulated: boolean
  readonly picks: readonly IssuePick[]
  readonly shortage: string
}

export interface ReceiptSimResult {
  readonly simulated: boolean
  readonly errors: Readonly<Record<string, readonly string[]>>
  readonly received_total: string
  readonly remaining_after: Readonly<Record<string, string>>
}

export interface OpResult {
  readonly name: string
  readonly status: string
}

export interface StocktakeVarianceRow {
  readonly item: string
  readonly lot: string
  readonly book: string
  readonly counted: string
}
