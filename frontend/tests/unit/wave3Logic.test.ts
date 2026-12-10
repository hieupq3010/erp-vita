import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { ACTION_LABEL, allowedActions, classifyAdjustment, lineMath, logActionLabel, statusText, sameCustomer, sameLines, totalsOf, validateCancelWithMinutes, validateDocument, validTaxCode, vnd } from '../../src/modules/einvoice/logic'
import { filterPolicies, nextVersionOf, readLabel, statusTone, validateDraft } from '../../src/modules/hrm_comp/policyAdmin'
import { buildDefinition, cmp, describeRule, emptyForm, formFromVersion, metricsOf, metricValue, validateForm } from '../../src/modules/hrm_comp/ruleForm'
import type { PolicyOverview, RuleVersion } from '../../src/modules/hrm_comp/types'
import { canCommit, checkFile, fieldsFor, filterLines, lineProblem, toBase64, validateMapping } from '../../src/modules/treasury/statementLogic'
import type { StatementLine, StatementMapping, StatementPreview } from '../../src/modules/treasury/types'

const rule = (over: Partial<RuleVersion> = {}): RuleVersion =>
  ({
    rule_key: 'R@2026-01-01',
    code: 'R',
    kind: 'TIERED',
    metric: 'doanh_thu',
    positions: ['Sales'],
    effective_from: '2026-01-01',
    in_effect: true,
    definition: { code: 'R', kind: 'TIERED', metric: 'doanh_thu', tiers: [{ upto: '100', value: '1' }, { upto: null, value: '2' }], mix: [{ metric: 'a' }], multiplier_metric: 'cir' },
    ...over,
  }) as RuleVersion

describe('ruleForm', () => {
  it('keeps non-owned definition fields on round trip', () => {
    const f = formFromVersion(rule(), '2026-12-10')
    expect(f.effective_from).toBe('2026-12-10')
    expect(f.base['mix']).toBeDefined()
    const d = buildDefinition(f)
    expect(d['mix']).toEqual([{ metric: 'a' }])
    expect(d['tiers']).toEqual([
      { upto: '100', value: '1' },
      { upto: null, value: '2' },
    ])
  })

  it('validates kinds', () => {
    const f = emptyForm('2026-12-10')
    expect(Object.keys(validateForm(f))).toEqual(expect.arrayContaining(['code', 'metric', 'rate']))
    f.code = 'THUONG_DT'
    f.metric = 'doanh_thu'
    f.rate = '1.5'
    expect(validateForm(f)).toEqual({})
    f.floor = '10'
    f.cap = '5'
    expect(validateForm(f)['cap']).toBeDefined()
    f.cap = ''
    f.floor = ''
    f.gates.push({ metric: '', op: '>=', value: 'x' })
    expect(validateForm(f)['gate0']).toBeDefined()
  })

  it('tiers must ascend and end open', () => {
    const f = emptyForm('2026-12-10')
    Object.assign(f, { code: 'T', kind: 'BRACKET', metric: 'm' })
    f.tiers = [
      { upto: '10', value: '1' },
      { upto: '5', value: '2' },
      { upto: '', value: '3' },
    ]
    expect(validateForm(f)['tiers']).toContain('tăng dần')
    f.tiers = [
      { upto: '5', value: '1' },
      { upto: '10', value: '3' },
    ]
    expect(validateForm(f)['tiers']).toContain('Bậc cuối')
    f.tiers = [
      { upto: '5', value: '1' },
      { upto: '', value: '3' },
    ]
    expect(validateForm(f)).toEqual({})
  })

  it('metricsOf lists every metric the rule reads', () => {
    const f = formFromVersion(rule(), '2026-12-10')
    f.gates.push({ metric: 'cong', op: '>=', value: '20' })
    expect(metricsOf(f)).toEqual(['a', 'cir', 'cong', 'doanh_thu'])
  })

  it('describeRule and metricValue', () => {
    expect(describeRule(rule())).toContain('2 bậc')
    expect(describeRule(rule({ kind: 'PERCENT', definition: { rate: '3' } }))).toBe('3% của doanh_thu')
    expect(metricValue('')).toBe('0')
    expect(metricValue('abc')).toBeNull()
  })

  it('cmp is a total order on decimals', () => {
    fc.assert(
      fc.property(fc.nat(1_000_000), fc.nat(1_000_000), (a, b) => {
        expect(cmp(String(a), String(b))).toBe(a === b ? 0 : a > b ? 1 : -1)
        expect(cmp(`${a}.50`, String(a))).toBe(1)
      }),
    )
  })
})

const ov = (o: Partial<PolicyOverview> = {}): PolicyOverview => ({ policy_code: 'P1', title: 'Quy chế thưởng', current_version: 1, draft_version: null, latest_version: 1, required: 10, read: 4, percent_read: 40, ...o }) as PolicyOverview

describe('policyAdmin', () => {
  it('validates draft and publish', () => {
    const f = { code: 'bad code', title: '', body: '<p> </p>', positions: [] as string[] }
    expect(Object.keys(validateDraft(f, { isNew: true, forPublish: true }))).toEqual(expect.arrayContaining(['code', 'title', 'body', 'positions']))
    const ok = { code: 'P-1', title: 'Quy chế', body: '<p>Nội dung</p>', positions: ['Sales'] }
    expect(validateDraft(ok, { isNew: true, forPublish: true })).toEqual({})
    expect(validateDraft({ ...ok, positions: [] }, { isNew: false, forPublish: false })).toEqual({})
  })

  it('labels and filters', () => {
    expect(readLabel(ov())).toBe('4/10 (40%)')
    expect(readLabel(ov({ required: 0 }))).toContain('Chưa có')
    expect(nextVersionOf(ov({ latest_version: 3 }))).toBe(4)
    expect(statusTone('PUBLISHED')).toBe('success')
    const rows = [ov(), ov({ policy_code: 'P2', title: 'Nháp', current_version: null, draft_version: 1, required: 5, read: 5 })]
    expect(filterPolicies(rows, 'effective', '')).toHaveLength(1)
    expect(filterPolicies(rows, 'draft', '')).toHaveLength(1)
    expect(filterPolicies(rows, 'unread', '').map((r) => r.policy_code)).toEqual(['P1'])
    expect(filterPolicies(rows, 'all', 'nháp')).toHaveLength(1)
  })
})

const mapping = (o: Partial<StatementMapping> = {}): StatementMapping => ({ date: null, description: null, reference: null, debit: null, credit: null, amount: null, balance: null, ...o })
const line = (status: StatementLine['status'], extra: Partial<StatementLine> = {}): StatementLine => ({ line: 1, status, date: '', direction: '', amount: '', description: '', reference: '', key: '', errors: [], warnings: [], ...extra })

describe('statementLogic', () => {
  it('validates mapping per mode', () => {
    expect(validateMapping(mapping(), 'SPLIT')).toContain('Ngày')
    expect(validateMapping(mapping({ date: 0 }), 'SPLIT')).toContain('Ghi nợ')
    expect(validateMapping(mapping({ date: 0, credit: 2 }), 'SPLIT')).toBeNull()
    expect(validateMapping(mapping({ date: 0 }), 'SIGNED')).toContain('Số tiền')
    expect(validateMapping(mapping({ date: 0, amount: 1 }), 'SIGNED')).toBeNull()
    expect(fieldsFor('SIGNED')).toContain('amount')
    expect(fieldsFor('SPLIT')).not.toContain('amount')
  })

  it('checks file name and size', () => {
    expect(checkFile('a.pdf', 10)).not.toBeNull()
    expect(checkFile('a.CSV', 0)).not.toBeNull()
    expect(checkFile('a.csv', 3 * 1024 * 1024)).not.toBeNull()
    expect(checkFile('a.xlsx', 1000)).toBeNull()
  })

  it('base64 round trip', () => {
    fc.assert(
      fc.property(fc.uint8Array({ maxLength: 70_000 }), (bytes) => {
        const back = Uint8Array.from(atob(toBase64(bytes)), (c) => c.charCodeAt(0))
        expect([...back]).toEqual([...bytes])
      }),
      { numRuns: 20 },
    )
  })

  it('filters lines and gates commit', () => {
    const ls = [line('OK'), line('ERROR', { errors: ['date'] }), line('DUPLICATE')]
    expect(filterLines(ls, 'ALL')).toHaveLength(3)
    expect(filterLines(ls, 'ERROR')).toHaveLength(1)
    expect(lineProblem(ls[1] as StatementLine)).toBe('Ngày không hợp lệ')
    expect(lineProblem(ls[2] as StatementLine)).toContain('Đã có')
    const p = { ok: 1, insufficient_funds: false } as StatementPreview
    expect(canCommit(p)).toBe(true)
    expect(canCommit({ ...p, ok: 0 })).toBe(false)
    expect(canCommit({ ...p, insufficient_funds: true })).toBe(false)
  })
})

describe('einvoice logic', () => {
  it('state machine mirror', () => {
    expect(allowedActions('ADJUSTED')).toEqual(['adjust', 'replace', 'cancel'])
    expect(ACTION_LABEL.replace).toBe('Thay thế')
  })

  it('log labels', () => {
    expect(logActionLabel('tax_adjust')).toBe('Điều chỉnh')
    expect(logActionLabel('issue')).toBe('Phát hành')
    expect(logActionLabel('lookup')).toBe('lookup')
    expect(statusText('ISSUED')).toBe('Đã phát hành')
    expect(statusText('')).toBe('')
  })

  it('cancel needs agreement minutes', () => {
    expect(validateCancelWithMinutes('sai', '2026-12-10', ' ')).toContain('biên bản')
    expect(validateCancelWithMinutes('', '2026-12-10', 'BB1')).toContain('lý do')
    expect(validateCancelWithMinutes('sai', '10/12', 'BB1')).toContain('YYYY')
    expect(validateCancelWithMinutes('sai', '2026-12-10', 'BB1')).toBeNull()
  })

  it('line math rounds HALF_UP per line like the server', () => {
    expect(lineMath({ name: 'a', qty: '3', net_rate: '33333.5', vat_rate: '8' })).toEqual({ net: 100001n, tax: 8000n })
    expect(lineMath({ name: 'a', qty: '0', net_rate: '1', vat_rate: '8' })).toBeNull()
    expect(totalsOf([
      { name: 'a', qty: '2', net_rate: '1000', vat_rate: '10' },
      { name: 'b', qty: '1', net_rate: '500', vat_rate: '0' },
    ])).toEqual({ net: 2500n, tax: 200n, grand: 2700n })
    expect(totalsOf([])).toEqual({ net: 0n, tax: 0n, grand: 0n })
    expect(vnd(1234567n)).toBe('1.234.567 đ')
    expect(vnd(-1000n)).toBe('-1.000 đ')
  })

  it('adjust kind follows grand total', () => {
    expect(classifyAdjustment(100n, 150n, false, true)).toBe('INCREASE')
    expect(classifyAdjustment(100n, 50n, false, true)).toBe('DECREASE')
    expect(classifyAdjustment(100n, 100n, true, false)).toBe('INFO')
    expect(classifyAdjustment(100n, 100n, true, true)).toBeNull()
  })

  it('validates document and tax code', () => {
    expect(validTaxCode('')).toBe(true)
    expect(validTaxCode('0312345678')).toBe(true)
    expect(validTaxCode('0312345678-001')).toBe(true)
    expect(validTaxCode('12345')).toBe(false)
    const c = { name: 'A', tax_code: '123', address: '', email: 'x' }
    const e = validateDocument(c, [])
    expect(e.taxCode).toBeDefined()
    expect(e.email).toBeDefined()
    expect(e.lines).toBeDefined()
    expect(validateDocument({ ...c, tax_code: '', email: '' }, [{ name: 'h', qty: '1', net_rate: '10', vat_rate: '8' }])).toEqual({})
  })

  it('sameLines compares numerically', () => {
    const a = [{ name: 'x', qty: '1', net_rate: '10', vat_rate: '8' }]
    expect(sameLines(a, [{ name: 'x ', qty: '1.0', net_rate: '10.00', vat_rate: '8' }])).toBe(true)
    expect(sameLines(a, [{ name: 'x', qty: '2', net_rate: '10', vat_rate: '8' }])).toBe(false)
    expect(sameCustomer({ name: 'A', tax_code: '', address: '', email: '' }, { name: ' A', tax_code: '', address: '', email: '' })).toBe(true)
  })

  it('property: grand = net + tax, both non-negative', () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ qty: fc.integer({ min: 1, max: 999 }), price: fc.integer({ min: 0, max: 10_000_000 }), vat: fc.constantFrom('0', '5', '8', '10') }), { minLength: 1, maxLength: 8 }),
        (ls) => {
          const t = totalsOf(ls.map((l) => ({ name: 'n', qty: String(l.qty), net_rate: String(l.price), vat_rate: l.vat })))
          expect(t).not.toBeNull()
          if (t) {
            expect(t.grand).toBe(t.net + t.tax)
            expect(t.tax >= 0n && t.net >= 0n).toBe(true)
          }
        },
      ),
    )
  })
})
