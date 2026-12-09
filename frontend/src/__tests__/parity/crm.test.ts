import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  LEAD_STATUSES,
  PIPELINES,
  canDropDeal,
  canDropLead,
  columnTotal,
  cycleText,
  cycleTone,
  groupLeads,
  isOpenLead,
  missingSources,
  needsLostReason,
  profileTone,
  slaLabel,
  slaTone,
} from '../../modules/crm/logic'
import { crmRoutes } from '../../modules/crm/routes'
import type { Customer360, DealCard, DealColumn, LeadRow } from '../../modules/crm/types'

const card = (over: Partial<DealCard> = {}): DealCard => ({
  name: 'D1',
  title: 'Deal 1',
  customer: 'C1',
  stage: 'A',
  stage_since: '2026-12-01',
  amount: '100.00',
  sales_person: 's',
  status: 'Open',
  sla: { days_in_stage: 2, max_days: 5, overdue: false, days_over: 0 },
  reachable: ['B', 'Thua'],
  ...over,
})

describe('lead', () => {
  it('Converted chỉ qua nút chuyển đổi và là trạng thái cuối', () => {
    expect(canDropLead('Open', 'Converted')).toBe(false)
    expect(canDropLead('Converted', 'Open')).toBe(false)
    expect(canDropLead('Open', 'Open')).toBe(false)
    expect(canDropLead('Open', 'Replied')).toBe(true)
    expect(canDropLead('Open', 'Không có')).toBe(false)
  })

  it('đang mở = không thuộc Converted/Do Not Contact/Lost Quotation', () => {
    expect(isOpenLead('Open')).toBe(true)
    expect(['Converted', 'Do Not Contact', 'Lost Quotation'].some(isOpenLead)).toBe(false)
  })

  it('groupLeads giữ mọi lead (không mất dữ liệu)', () => {
    const row = (name: string, status: string): LeadRow => ({
      name,
      lead_name: name,
      company_name: '',
      mobile_no: '',
      email_id: '',
      city: '',
      source: '',
      status,
      lead_owner: '',
      score: 0,
      band: 'COLD',
    })
    fc.assert(
      fc.property(fc.array(fc.constantFrom(...LEAD_STATUSES), { maxLength: 30 }), (sts) => {
        const rows = sts.map((s, i) => row(`L${i}`, s))
        const g = groupLeads(rows)
        const n = Object.values(g).reduce((a, b) => a + b.length, 0)
        expect(n).toBe(rows.length)
      }),
    )
  })
})

describe('deal', () => {
  it('chỉ kéo tới bước server cho phép và deal đang mở', () => {
    expect(canDropDeal(card(), 'B')).toBe(true)
    expect(canDropDeal(card(), 'Z')).toBe(false)
    expect(canDropDeal(card({ status: 'Won' }), 'B')).toBe(false)
    expect(needsLostReason('Thua')).toBe(true)
    expect(needsLostReason('B')).toBe(false)
  })

  it('SLA', () => {
    expect(slaLabel(card())).toBe('2/5 ngày')
    const late = card({ sla: { days_in_stage: 9, max_days: 5, overdue: true, days_over: 4 } })
    expect(slaLabel(late)).toBe('Quá hạn 4 ngày')
    expect(slaTone(late)).toBe('late')
    expect(slaTone(card({ sla: { days_in_stage: 1, max_days: null, overdue: false, days_over: 0 } }))).toBe('none')
  })

  it('tổng cột cộng đúng, không dùng float', () => {
    const col = (amounts: string[]): DealColumn => ({
      stage: 'A',
      probability: 10,
      max_days: 5,
      phase: 'x',
      deals: amounts.map((a, i) => card({ name: `D${i}`, amount: a })),
    })
    expect(columnTotal(col(['0.10', '0.20']))).toBe('0.30')
    expect(columnTotal(col(['1000000000000000.01', '0.99']))).toBe('1000000000000001.00')
    expect(columnTotal(col([]))).toBe('0.00')
    fc.assert(
      fc.property(fc.array(fc.integer({ min: 0, max: 10 ** 9 }), { maxLength: 20 }), (cents) => {
        const total = cents.reduce((a, b) => a + b, 0)
        const amounts = cents.map((c) => `${Math.floor(c / 100)}.${String(c % 100).padStart(2, '0')}`)
        expect(columnTotal(col(amounts))).toBe(`${Math.floor(total / 100)}.${String(total % 100).padStart(2, '0')}`)
      }),
    )
  })

  it('có 7 luồng', () => {
    expect(PIPELINES).toHaveLength(7)
  })
})

describe('khách 360', () => {
  const c = (over: Partial<Customer360> = {}): Customer360 => ({
    customer: 'C',
    profile_score: 40,
    ltv: '0',
    aov: '0',
    order_count: 0,
    receivable: '0',
    open_tickets: 0,
    active_contracts: 0,
    cycle: { thung_total: '0', days_per_thung: '10', next_date: null, days_left: null },
    timeline: [],
    sources_available: [],
    ...over,
  })

  it('chu kỳ', () => {
    expect(cycleText(c().cycle)).toBe('Chưa đủ dữ liệu')
    expect(cycleTone({ thung_total: '1', days_per_thung: '1', next_date: '2026-12-20', days_left: -2 })).toBe('late')
    expect(cycleTone({ thung_total: '1', days_per_thung: '1', next_date: '2026-12-20', days_left: 5 })).toBe('soon')
    expect(cycleText({ thung_total: '1', days_per_thung: '1', next_date: '2026-12-20', days_left: 0 })).toContain('hôm nay')
  })

  it('nguồn chưa kết nối được nêu rõ (null-object)', () => {
    expect(missingSources(c())).toEqual(['Đơn hàng', 'Công nợ', 'Ticket', 'Hợp đồng'])
    expect(missingSources(c({ sources_available: ['orders', 'receivable', 'tickets', 'contracts'] }))).toEqual([])
  })

  it('điểm hồ sơ', () => {
    expect([profileTone(10), profileTone(60), profileTone(90)]).toEqual(['low', 'mid', 'high'])
  })
})

describe('routes', () => {
  it('mọi route nằm dưới /vita và gắn module + quyền', () => {
    for (const r of crmRoutes) {
      expect(r.path.startsWith('/vita/')).toBe(true)
      const need: Record<string, string> = { '/vita/crm/trash': 'delete', '/vita/crm/import': 'create' }
      expect(r.meta).toMatchObject({ module: 'mod_crm', requires: need[r.path] ?? 'read' })
    }
  })
})
