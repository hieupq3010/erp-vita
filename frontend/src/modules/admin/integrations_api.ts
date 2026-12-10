import { callMethod } from '../../core/api'
import type { IntegrationMode, IntegrationReport, IntegrationsState } from './integrations_logic'

const P = 'vita_erp.vita_core.integration_api.'

export function fetchIntegrations(): Promise<IntegrationsState> {
  return callMethod<IntegrationsState>(`${P}get_integrations`)
}

export function testIntegration(provider: string): Promise<IntegrationReport> {
  return callMethod<IntegrationReport>(`${P}test_integration_connection`, { provider })
}

export function setIntegrationMode(mode: IntegrationMode): Promise<IntegrationsState> {
  return callMethod<IntegrationsState>(`${P}set_integration_mode`, { mode })
}
