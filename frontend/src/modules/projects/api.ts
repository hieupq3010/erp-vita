import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { Board, ColumnId, Counters, MoveResult, ProjectRow } from './types'

const p = (fn: string): string => methodPath('mod_projects', `projects.${fn}`)

export function listProjects(): Promise<ProjectRow[]> {
  return callMethod<ProjectRow[]>(p('list_projects'), {})
}

export function board(project = ''): Promise<Board> {
  return callMethod<Board>(p('board'), { project })
}

export function counters(): Promise<Counters> {
  return callMethod<Counters>(p('counters'), {})
}

/** Không ghi DB. */
export function simulateMove(name: string, target: ColumnId, reason = ''): Promise<{ status: string; action: string }> {
  return callMethod(p('simulate_move'), { name, target, reason })
}

export function moveItem(name: string, target: ColumnId, reason = ''): Promise<MoveResult> {
  return callMethod<MoveResult>(p('move_item'), { name, target, reason })
}

export function toggleCheck(name: string, index: number, done: boolean): Promise<{ done: number; total: number }> {
  return callMethod(p('toggle_check'), { name, index, done: done ? 1 : 0 })
}

export function requestExtension(name: string, newDue: string, reason: string): Promise<{ requested: string }> {
  return callMethod(p('request_extension'), { name, new_due: newDue, reason })
}

export function decideExtension(name: string, approve: boolean): Promise<{ approved: boolean }> {
  return callMethod(p('decide_extension'), { name, approve: approve ? 1 : 0 })
}
