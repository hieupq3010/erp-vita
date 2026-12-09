import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { Board, ColumnId, Counters, MoveResult } from './types'

const p = (fn: string): string => methodPath('mod_projects', `projects.${fn}`)


export function board(project = ''): Promise<Board> {
  return callMethod<Board>(p('board'), { project })
}

export function counters(): Promise<Counters> {
  return callMethod<Counters>(p('counters'), {})
}


export function moveItem(name: string, target: ColumnId, reason = ''): Promise<MoveResult> {
  return callMethod<MoveResult>(p('move_item'), { name, target, reason })
}



