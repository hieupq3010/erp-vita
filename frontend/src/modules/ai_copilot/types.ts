export interface AiStatus {
  enabled: boolean
  period: string
  budget_cap: string
  spent: string
}

export interface CopilotSuggestion {
  summary: string
  replies: string[]
  actions: string[]
  auto_send: false
}

export interface SimulateResult {
  allowed: boolean
  estimated_cost: string
  remaining: string
}
