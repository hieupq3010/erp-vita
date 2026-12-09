import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { Board, BoardQuery, ColumnKey, KetQua, MoveResult } from './types'

const p = (fn: string): string => methodPath('mod_tender_kanban', `tender_kanban.${fn}`)

export function loadBoard(q: BoardQuery): Promise<Board> {
  return callMethod<Board>(p('board'), { kind: q.kind, search: q.search, hospital: q.hospital, sla: q.sla, owner: q.owner })
}

export function moveTender(name: string, column: ColumnKey, ketQua: KetQua | '' = '', trangThai = ''): Promise<MoveResult> {
  return callMethod<MoveResult>(p('move'), { name, column, ket_qua: ketQua, trang_thai: trangThai })
}

/** Không ghi DB. */
export function simulateMove(name: string, column: ColumnKey, ketQua: KetQua | '' = '', trangThai = ''): Promise<MoveResult> {
  return callMethod<MoveResult>(p('simulate_move'), { name, column, ket_qua: ketQua, trang_thai: trangThai })
}
