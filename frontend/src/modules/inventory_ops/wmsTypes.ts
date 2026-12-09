import type { IssuePick, JobAction, JobStage, TransferState, WaveState } from './types'

export type DeadlineBand = 'overdue' | 'today' | 'soon' | 'ok' | 'none'
export type ExpiryBandX = 'expired' | 'red' | 'yellow' | 'ok' | 'none'

export interface JobCardRow {
  readonly name: string
  readonly job_id: string
  readonly stage: JobStage
  readonly owner: string
  readonly ship_method: string
  readonly recipient: string
  readonly pending_action: string
  readonly line_count: number
  readonly deadline: string
  readonly deadline_band: DeadlineBand
  readonly trip: string
  readonly cod_amount: string
  readonly order_ref: string
}

export interface JobsBoard {
  readonly columns: readonly { readonly stage: JobStage; readonly jobs: readonly JobCardRow[] }[]
  readonly owners: readonly string[]
  readonly ship_methods: readonly string[]
  readonly pending_send: number
}

interface FefoHint {
  readonly picks: readonly { readonly lot: string; readonly qty: string; readonly expiry: string | null; readonly band: ExpiryBandX }[]
  readonly shortage: string
  readonly error: string
}

export interface JobLine {
  readonly item: string
  readonly qty: string
  readonly lot: string
  readonly deadline: string
  readonly deadline_band: DeadlineBand
  readonly hint: FefoHint | null
}

export interface JobDetail extends JobCardRow {
  readonly warehouse: string
  readonly lines: readonly JobLine[]
  readonly phone: string
  readonly address: string
  readonly carrier: string
  readonly tracking: string
  readonly ship_fee: string
  readonly fee_payer: string
  readonly cash_collected: string
  readonly fail_reason: string
  readonly delivered_on: string | null
  readonly photo: string
  readonly pii_purged: boolean
  readonly actions: readonly JobAction[]
}

export interface IssueQueueRow extends JobCardRow {
  readonly warehouse: string
  readonly lines: readonly { readonly item: string; readonly qty: string; readonly lot: string; readonly deadline: string; readonly deadline_band: DeadlineBand }[]
}

export interface IssueLineIn {
  readonly item: string
  readonly qty: string
  readonly lot: string
}

export interface IssueSim {
  readonly simulated: boolean
  readonly ok: boolean
  readonly error: string
  readonly message: string
  readonly lines: readonly { readonly item: string; readonly qty: string; readonly picks: readonly IssuePick[]; readonly shortage: string }[]
}

export interface InboundLine {
  readonly item: string
  readonly ordered: string
  readonly received: string
  readonly tracking: string
  readonly needs_expiry: boolean
  readonly catalog: readonly string[]
}

export interface InboundRow {
  readonly name: string
  readonly status: string
  readonly supplier: string
  readonly po: string
  readonly warehouse: string
  readonly lines: readonly InboundLine[]
}

export interface InboundLineIn {
  readonly item: string
  readonly qty: string
  readonly lot: string
  readonly expiry: string
  readonly serials: readonly string[]
}

export interface SerialCheck {
  readonly missing: readonly string[]
  readonly extra: readonly string[]
  readonly duplicate: readonly string[]
  readonly ok: boolean
}

export interface InboundSim {
  readonly simulated: boolean
  readonly errors: Readonly<Record<string, readonly string[]>>
  readonly received_total: string
}

export interface ExpiringRow {
  readonly warehouse: string
  readonly item: string
  readonly lot: string
  readonly qty: string
  readonly expiry: string
  readonly days_left: number
  readonly band: ExpiryBandX
}

export interface ReorderRow {
  readonly item: string
  readonly item_name: string
  readonly on_hand: string
  readonly reorder_level: string
  readonly short: string
}

export interface OwnerStock {
  readonly owner: string
  readonly qty: string
  readonly items: readonly {
    readonly item: string
    readonly qty: string
    readonly lots: readonly { readonly warehouse: string; readonly lot: string; readonly qty: string; readonly expiry: string | null; readonly band: ExpiryBandX }[]
  }[]
}

export interface WaveCandidate {
  readonly name: string
  readonly owner: string
  readonly recipient: string
  readonly lines: readonly { readonly item: string; readonly qty: string; readonly lot: string }[]
}

export interface WaveOwnerGroup {
  readonly owner: string
  readonly items: readonly {
    readonly item: string
    readonly item_name: string
    readonly qty: string
    readonly pack_text: string
    readonly lots: readonly { readonly lot: string; readonly qty: string; readonly expiry: string | null; readonly location: string }[]
  }[]
}

export interface WaveSim {
  readonly simulated: boolean
  readonly owners: readonly WaveOwnerGroup[]
  readonly shortages: readonly { readonly order_id: string; readonly item: string; readonly qty: string }[]
}

export interface WaveRow {
  readonly name: string
  readonly status: WaveState
  readonly warehouse: string
  readonly lines: number
  readonly modified: string
}

export interface TripJobRow {
  readonly name: string
  readonly seq: number
  readonly stage: JobStage
  readonly recipient: string
  readonly address: string
  readonly cod_amount: string
  readonly fail_reason: string
}

export interface TripView {
  readonly name: string
  readonly driver: string
  readonly plate: string
  readonly state: string
  readonly cash: string
  readonly jobs: readonly TripJobRow[]
}

export interface CashOwnerRow {
  readonly owner: string
  readonly collected: string
  readonly handed: string
  readonly advance: string
  readonly holding: string
}

export interface HandoverRow {
  readonly name: string
  readonly status: string
  readonly owner: string
  readonly amount: string
  readonly receiver: string
  readonly note: string
  readonly by: string
  readonly modified: string
}

export interface CashOverview {
  readonly owners: readonly CashOwnerRow[]
  readonly recent: readonly HandoverRow[]
}

export interface TransferLineView {
  readonly item: string
  readonly lot: string
  readonly qty: string
  readonly received: string
  readonly returned: string
}

export interface TransferDoc {
  readonly name: string
  readonly status: TransferState
  readonly source: string
  readonly dest: string
  readonly lines: readonly TransferLineView[]
}
