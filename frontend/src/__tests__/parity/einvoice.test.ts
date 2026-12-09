import { describe, expect, it } from 'vitest'
import { ACTIONS, allowedActions, isTerminal, validateCancel } from '../../modules/einvoice/logic'
import { einvoiceRoutes } from '../../modules/einvoice/routes'
import type { InvoiceStatus } from '../../modules/einvoice/types'

describe('einvoice logic', () => {
  it('mirrors backend state machine', () => {
    expect(allowedActions('DRAFT')).toEqual(['issue', 'cancel'])
    expect(allowedActions('ISSUED')).toEqual(['adjust', 'replace', 'cancel'])
    expect(allowedActions('ERROR')).toEqual(['issue', 'cancel'])
  })

  it('terminal states allow nothing', () => {
    const terminal: InvoiceStatus[] = ['REPLACED', 'CANCELLED']
    for (const s of terminal) {
      expect(isTerminal(s)).toBe(true)
      expect(allowedActions(s)).toEqual([])
    }
    expect(ACTIONS).toHaveLength(4)
  })

  it('cancel needs reason and ISO date', () => {
    expect(validateCancel(' ', '2026-12-09')).not.toBeNull()
    expect(validateCancel('sai MST', '09/12/2026')).not.toBeNull()
    expect(validateCancel('sai MST', '2026-12-09')).toBeNull()
  })

  it('routes carry module meta', () => {
    for (const r of einvoiceRoutes) expect(r.meta?.['module']).toBe('mod_einvoice')
  })
})
