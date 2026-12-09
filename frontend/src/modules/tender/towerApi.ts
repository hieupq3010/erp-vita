import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { AnnexSim, Basket, Contract, CostSim, LineInput, LotExplain, MinMaxRow, PoolRow, RuleInput, Tower, Workspace } from './towerTypes'

const t = (fn: string): string => methodPath('mod_tender_moq', `tower.${fn}`)
const js = (v: unknown): string => JSON.stringify(v)

export const loadTower = (): Promise<Tower> => callRead<Tower>(t('control_tower'))
export const loadContract = (tender: string): Promise<Contract> => callRead<Contract>(t('contract_detail'), { tender })
export const simulateAnnex = (tender: string, delta_qty: string): Promise<AnnexSim> => callRead<AnnexSim>(t('simulate_annex'), { tender, delta_qty })
export const addAnnex = (tender: string, annex_no: string, delta_qty: string, note: string, signed_on: string): Promise<{ name: string; amended_delta: string }> =>
  callMethod(t('add_annex'), { tender, annex_no, delta_qty, note, signed_on })
export const loadWorkspace = (): Promise<Workspace> => callRead<Workspace>(t('call_off_workspace'))
export const explainLots = (item: string, qty: string, delivery_date: string, requirement: Record<string, unknown>): Promise<LotExplain> =>
  callRead<LotExplain>(t('explain_lots'), { item, qty, delivery_date, requirement: js(requirement) })
export const reserveStock = (item: string, qty: string, delivery_date: string, requirement: Record<string, unknown>): Promise<unknown> =>
  callMethod(methodPath('mod_tender_moq', 'tender_moq.reserve_stock'), { item, qty, delivery_date, requirement: js(requirement) })
export const loadMinMax = (): Promise<MinMaxRow[]> => callRead<MinMaxRow[]>(t('minmax_board'))
export const saveRule = (r: RuleInput): Promise<{ name: string }> => callMethod(t('save_rule'), { ...r })
export const loadPools = (): Promise<PoolRow[]> => callRead<PoolRow[]>(t('pool_list'))
export const loadBasket = (pool: string): Promise<Basket> => callRead<Basket>(t('pool_basket'), { pool })
export const saveLines = (pool: string, lines: readonly LineInput[]): Promise<{ lines: number }> => callMethod(t('save_pool_lines'), { pool, lines: js(lines) })
export const simulateCost = (pool: string, amount: string, method: string): Promise<CostSim> => callRead<CostSim>(t('simulate_landed_cost'), { pool, amount, method })
export const postCost = (pool: string, cost_type: string, amount: string, method: string): Promise<{ name: string; allocated_total: string }> =>
  callMethod(t('post_landed_cost'), { pool, cost_type, amount, method })
export const lockPool = (pool: string): Promise<{ locked: boolean; reasons: string[] }> => callMethod(t('lock_pool_saved'), { pool })
