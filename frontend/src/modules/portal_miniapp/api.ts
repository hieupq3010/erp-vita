import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import { kbParams } from './logic'
import type { KbPage } from './types'

const M = 'mod_portal_miniapp'
const p = (fn: string): string => methodPath(M, `api.${fn}`)

export const fetchKb = (q: string, page: number, pageSize: number): Promise<KbPage> =>
  callMethod<KbPage>(p('kb_public'), kbParams(q, page, pageSize))
