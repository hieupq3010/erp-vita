export type ColumnKey = 'thong_bao' | 'chuan_bi' | 'nop_thau' | 'mo_thau' | 'ket_qua' | 'thang_thua'
export type SlaBucket = 'overdue' | 'due_3d' | 'due_10d' | 'later' | 'none'
export type DeadlineKind = 'overdue' | 'red' | 'orange' | 'green' | 'date' | 'hidden' | 'none'
export type BoardKind = 'tat_ca' | 'dang_theo' | 'cho_ket_qua' | 'cua_toi'

export interface TenderCard {
  name: string
  tender_name: string
  customer: string
  status: string
  giai_doan: string
  bid_close: string | null
  handler: string
  phu_trach: string
  sales_person: string
  notice_no: string
  /** Tiền là chuỗi hoặc null khi xem rút gọn (server đã che). */
  bid_value: string | null
  guarantee_amount: string | null
  restricted: boolean
  deadline: { kind: DeadlineKind; text: string }
  sla: SlaBucket
}

export interface BoardColumn {
  key: ColumnKey
  label: string
  color: 'gray' | 'blue' | 'orange' | 'purple' | 'yellow' | 'green'
  cards: TenderCard[]
}

export interface Board {
  columns: BoardColumn[]
  filters: { kinds: BoardKind[]; sla: SlaBucket[] }
}

export interface BoardQuery {
  kind: BoardKind
  search: string
  hospital: string
  sla: SlaBucket | ''
  owner: string
}

export interface MoveResult {
  name: string
  status: string
  giai_doan: string
}

export type KetQua = 'thang' | 'thua'
