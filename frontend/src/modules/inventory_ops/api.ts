import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { IssueSimResult, JobAction, OpResult, ReceiptSimResult } from './types'

const M = 'mod_inventory_ops'
const p = (fn: string): string => methodPath(M, `inventory_ops.${fn}`)

export function simulateIssue(warehouse: string, item: string, qty: string, designatedLot?: string): Promise<IssueSimResult> {
  return callMethod<IssueSimResult>(p('simulate_issue'), { warehouse, item, qty, designated_lot: designatedLot ?? null })
}

export function simulateReceipt(warehouse: string, lines: readonly Record<string, unknown>[]): Promise<ReceiptSimResult> {
  return callMethod<ReceiptSimResult>(p('simulate_receipt'), { warehouse, lines: JSON.stringify(lines) })
}

export function simulateTransfer(source: string, dest: string, lines: readonly Record<string, unknown>[]): Promise<{ simulated: boolean; state: string }> {
  return callMethod<{ simulated: boolean; state: string }>(p('simulate_transfer'), { source, dest, lines: JSON.stringify(lines) })
}

export function createStocktake(warehouse: string): Promise<OpResult> {
  return callMethod<OpResult>(p('create_stocktake'), { warehouse })
}

export function stocktakeStep(name: string, step: 'start_count' | 'post_stocktake_adjustment'): Promise<OpResult> {
  return callMethod<OpResult>(p(step), { name })
}

export function submitCount(name: string, counted: Readonly<Record<string, string>>): Promise<OpResult> {
  return callMethod<OpResult>(p('submit_count'), { name, counted: JSON.stringify(counted) })
}

export function decideStocktake(name: string, approve: boolean): Promise<OpResult> {
  return callMethod<OpResult>(p('decide_stocktake'), { name, approve: approve ? 1 : 0 })
}

export function jobAction(name: string, action: JobAction, args: Readonly<Record<string, unknown>> = {}): Promise<OpResult> {
  return callMethod<OpResult>(p('job_action'), { name, action, args: JSON.stringify(args) })
}
