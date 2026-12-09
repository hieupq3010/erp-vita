import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { AiStatus, CopilotSuggestion, SimulateResult } from './types'

const M = 'mod_ai_copilot'
const p = (fn: string): string => methodPath(M, `api.${fn}`)

export const fetchAiStatus = (): Promise<AiStatus> => callMethod<AiStatus>(p('status'))

export const simulateAi = (prompt: string): Promise<SimulateResult> => callMethod<SimulateResult>(p('simulate'), { prompt })

export const fetchSuggestion = (conversation_id: string): Promise<CopilotSuggestion> =>
  callMethod<CopilotSuggestion>(p('suggest'), { conversation_id })
