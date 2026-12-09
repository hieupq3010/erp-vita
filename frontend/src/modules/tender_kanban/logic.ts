/** Logic hiển thị thuần của kanban thầu. Server tính lại mọi guard; đây chỉ để tô vùng thả và hỏi kết quả. */
import type { Board, BoardColumn, ColumnKey, DeadlineKind, KetQua, SlaBucket, TenderCard } from './types'

export const COLUMN_ORDER: readonly ColumnKey[] = ['thong_bao', 'chuan_bi', 'nop_thau', 'mo_thau', 'ket_qua', 'thang_thua']

export const COLUMN_LABEL: Readonly<Record<ColumnKey, string>> = {
  thong_bao: 'Thông báo mời thầu',
  chuan_bi: 'Chuẩn bị hồ sơ',
  nop_thau: 'Nộp thầu',
  mo_thau: 'Biên bản mở thầu',
  ket_qua: 'Kết quả lựa chọn nhà thầu',
  thang_thua: 'Thắng / Thua',
}

export const WON_STATUSES =['Trúng toàn bộ', 'Trúng một phần', 'Đã ký hợp đồng'] as const
export const LOST_STATUSES = ['Trượt', 'Hủy thầu'] as const

const STATUS_COLUMN: Readonly<Record<string, ColumnKey>> = {
  'Theo dõi kế hoạch': 'thong_bao',
  'Mời thầu': 'thong_bao',
  'Chuẩn bị hồ sơ': 'chuan_bi',
  'Đã nộp': 'nop_thau',
  'Mở thầu & Đánh giá': 'mo_thau',
  'Trúng toàn bộ': 'thang_thua',
  'Trúng một phần': 'thang_thua',
  'Đã ký hợp đồng': 'thang_thua',
  Trượt: 'thang_thua',
  'Hủy thầu': 'thang_thua',
}

export function columnOfStatus(status: string): ColumnKey | null {
  return STATUS_COLUMN[status] ?? null
}

/** Đang ở cột nào, kể cả cột 5 (chỉ kéo tay, không có status riêng). */
export function columnOfCard(c: TenderCard): ColumnKey | null {
  const base = columnOfStatus(c.status)
  if (base === 'mo_thau' && c.giai_doan === 'Kết quả lựa chọn nhà thầu') return 'ket_qua'
  return base
}

/** Xem rút gọn (đã che) không kéo được: khớp guard server. */
export function canDrag(c: TenderCard, canWrite: boolean): boolean {
  return canWrite && !c.restricted
}

/** Có thể thả vào cột này không (không cùng cột; cột Thắng/Thua cho đổi giữa kết quả khác nhau). */
export function canDropOn(c: TenderCard, target: ColumnKey, canWrite: boolean): boolean {
  if (!canDrag(c, canWrite)) return false
  const here = columnOfCard(c)
  if (here === null) return false
  return target === 'thang_thua' ? true : here !== target
}

export function needsResult(target: ColumnKey): boolean {
  return target === 'thang_thua'
}

export function statusChoices(kq: KetQua): readonly string[] {
  return kq === 'thang' ? WON_STATUSES : LOST_STATUSES
}

export function defaultStatus(kq: KetQua): string {
  return statusChoices(kq)[0] ?? ''
}

export function deadlineTone(kind: DeadlineKind): 'late' | 'warn' | 'ok' | 'plain' | 'hidden' {
  switch (kind) {
    case 'overdue':
    case 'red':
      return 'late'
    case 'orange':
      return 'warn'
    case 'green':
      return 'ok'
    case 'date':
      return 'plain'
    default:
      return 'hidden'
  }
}

export const SLA_LABEL: Readonly<Record<SlaBucket, string>> = {
  overdue: 'Quá hạn',
  due_3d: 'Còn ≤ 3 ngày',
  due_10d: 'Còn ≤ 10 ngày',
  later: 'Còn lâu',
  none: 'Chưa có hạn',
}

export function countBySla(board: Board): Record<SlaBucket, number> {
  const out: Record<SlaBucket, number> = { overdue: 0, due_3d: 0, due_10d: 0, later: 0, none: 0 }
  for (const col of board.columns) for (const c of col.cards) out[c.sla] += 1
  return out
}

export function totalCards(board: Board): number {
  return board.columns.reduce((n, c: BoardColumn) => n + c.cards.length, 0)
}

