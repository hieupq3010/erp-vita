/**
 * Mock mod_retail: giá theo luật + chồng khuyến mại % (COMPOUNDING | ADDITIVE | EXCLUSIVE_BEST_WINS)
 * và tích luỹ theo Túi. Số học dùng phân số BigInt, không dùng float (khớp Decimal ở backend).
 */
import { parseDec, stringToCents } from '../money'
import { check, DT, dayOffset, fail, ITEMS, load, permsFor, rows, s, type Args, type Doc, type Handler } from './db'

interface Frac {
  readonly n: bigint
  readonly d: bigint
}

const TUI_PER_THUNG = 12n
const LIST_PRICE: Readonly<Record<string, bigint>> = { 'GANG-TAY': 100000n, 'KHAU-TRANG': 500000n, 'CON-70': 150000n }
export const MOCK_CUSTOMERS = [
  { name: 'Bệnh viện A', customer_group: 'Bệnh viện', market_segment: '' },
  { name: 'Nhà thuốc B', customer_group: 'Nhà thuốc', market_segment: '' },
]
/** Dòng hoá đơn bán của khách (mô phỏng Sales Invoice/Credit Note đã ghi sổ). */
const INVOICE_LINES: Readonly<Record<string, readonly { sku: string; qty: number; ret: boolean }[]>> = {
  'Bệnh viện A': [
    { sku: 'GANG-TAY', qty: 30, ret: false },
    { sku: 'GANG-TAY', qty: 5, ret: true },
    { sku: 'CON-70', qty: 4, ret: false },
  ],
  'Nhà thuốc B': [{ sku: 'GANG-TAY', qty: 50, ret: false }],
}
/** Số Túi trên 1 đơn vị tồn kho (1/conversion_factor); thiếu = SKU chưa khai báo quy đổi. */
const BAG_FACTOR: Readonly<Record<string, number>> = { 'GANG-TAY': 12, 'KHAU-TRANG': 6 }

const roundHalfUp = (f: Frac): bigint => (2n * f.n + f.d) / (2n * f.d)
const lt = (a: Frac, b: Frac): boolean => a.n * b.d < b.n * a.d
const scaled = (text: unknown): { n: bigint; d: bigint } => {
  const p = parseDec(s(text) || '0')
  if (p === null) return fail('ERR_ORDER_INPUT', 400, `invalid number ${s(text)}`)
  return { n: p.n, d: 10n ** BigInt(p.s) }
}
const factorOf = (pct: { n: bigint; d: bigint }): Frac => ({ n: 100n * pct.d - pct.n, d: 100n * pct.d })

interface Promo {
  readonly id: string
  readonly priority: number
  readonly pct: { n: bigint; d: bigint }
}

interface StackOut {
  final: bigint
  applied: string[]
  capped: boolean
  floored: boolean
}

/** Mirror promo_stack.stack_percent. */
function stackPercent(price: bigint, promos: Promo[], mode: string, cap: { n: bigint; d: bigint }, cost: bigint | null, canOverride: boolean): StackOut {
  let ordered = [...promos].sort((a, b) => a.priority - b.priority || a.id.localeCompare(b.id))
  if (mode === 'EXCLUSIVE_BEST_WINS' && ordered.length > 0) {
    const best = ordered.reduce((acc, p) => (p.pct.n * acc.pct.d > acc.pct.n * p.pct.d || (p.pct.n * acc.pct.d === acc.pct.n * p.pct.d && p.priority < acc.priority) ? p : acc))
    ordered = [best]
  }
  let raw: Frac = { n: price, d: 1n }
  if (mode === 'ADDITIVE') {
    const sum = ordered.reduce((acc, p) => acc + (p.pct.n * 1_000_000n) / p.pct.d, 0n)
    const capped = sum > 100_000_000n ? 100_000_000n : sum
    raw = { n: price * (100_000_000n - capped), d: 100_000_000n }
  } else {
    for (const p of ordered) {
      const f = factorOf(p.pct)
      raw = { n: raw.n * f.n, d: raw.d * f.d }
    }
  }
  const capF = factorOf(cap)
  const minByCap: Frac = { n: price * capF.n, d: capF.d }
  const capped = lt(raw, minByCap)
  let final: Frac = capped ? minByCap : raw
  let floored = false
  if (cost !== null && !canOverride && lt(final, { n: cost, d: 1n })) {
    final = { n: cost < price ? cost : price, d: 1n }
    floored = true
  }
  const out = roundHalfUp(final)
  return { final: out < 0n ? 0n : out, applied: ordered.map((p) => p.id), capped, floored }
}

function inWindow(r: Doc, today: string): boolean {
  const from = s(r['valid_from'])
  const to = s(r['valid_to'])
  return !(from !== '' && today < from) && !(to !== '' && today > to)
}

function selectPrice(list: bigint, rules: Doc[], qtyTui: bigint, group: string, customer: string, today: string): { price: bigint; rule: Doc | null } {
  let best: { key: [number, bigint]; price: bigint; rule: Doc } | null = null
  for (const r of rules) {
    const minThung = scaled(r['min_qty_thung'])
    if (r['enabled'] !== 1 || minThung.n * TUI_PER_THUNG > qtyTui * minThung.d || !inWindow(r, today)) continue
    const applies = r['applies_to']
    if (applies !== 'all' && !((applies === 'group' && group === r['target']) || (applies === 'customer' && customer === r['target']))) continue
    let price: bigint
    if (r['price_mode'] === 'percent') {
      const f = factorOf(scaled(r['discount_percent']))
      price = roundHalfUp({ n: list * f.n, d: f.d })
    } else price = BigInt(Math.trunc(Number(r['price'] ?? 0)))
    if (price <= 0n) continue
    const key: [number, bigint] = [Number(r['priority'] ?? 0), price]
    if (best === null || key[0] < best.key[0] || (key[0] === best.key[0] && key[1] < best.key[1])) best = { key, price, rule: r }
  }
  return best === null ? { price: list, rule: null } : { price: best.price, rule: best.rule }
}

function linesOf(raw: unknown): { item: string; qty_tui: string }[] {
  let data: unknown = raw
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw)
    } catch {
      return fail('ERR_ORDER_INPUT', 400, 'invalid lines')
    }
  }
  if (!Array.isArray(data) || data.length === 0) return fail('ERR_ORDER_INPUT', 400, 'order needs at least one line')
  return data.map((r) => ({ item: s((r as Args)['item']), qty_tui: s((r as Args)['qty_tui']) }))
}

function price(a: Args): Record<string, unknown> {
  const user = check('mod_retail', 'read')
  const perms = permsFor(user, 'mod_retail')
  const cust = MOCK_CUSTOMERS.find((c) => c.name === s(a['customer']))
  if (!cust) return fail('ERR_ORDER_INPUT', 400, `customer not found: ${s(a['customer'])}`)
  const db = load()
  const today = dayOffset(db, 0)
  const promos = rows(db, DT.promotion).filter((p) => p['enabled'] === 1 && inWindow(p, today)).sort((x, y) => Number(x['priority']) - Number(y['priority']) || x.name.localeCompare(y.name))
  const out: Record<string, unknown>[] = []
  let total = 0n
  for (const ln of linesOf(a['lines'])) {
    const qty = parseDec(ln.qty_tui)
    if (qty === null || qty.n <= 0n) return fail('ERR_ORDER_INPUT', 400, `qty must be positive for ${ln.item}`)
    const list = LIST_PRICE[ln.item]
    if (list === undefined) return fail('ERR_ORDER_INPUT', 400, `no list price for ${ln.item}`)
    const rules = rows(db, DT.priceRule).filter((r) => r['item'] === ln.item && r['enabled'] === 1)
    const base = selectPrice(list, rules, qty.n / 10n ** BigInt(qty.s), cust.customer_group, cust.name, today)
    const item = ITEMS.find((i) => i.item_code === ln.item)
    const cost = item ? BigInt(item.valuation_rate) : null
    let final = base.price
    let applied: string[] = []
    let capped = false
    let floored = false
    if (promos.length > 0 && (base.rule === null || base.rule['allow_promotions'] === 1)) {
      const caps = promos.map((p) => scaled(p['max_discount_cap'] ?? '50'))
      const cap = caps.reduce((m, c) => (c.n * m.d < m.n * c.d ? c : m))
      const res = stackPercent(base.price, promos.map((p) => ({ id: p.name, priority: Number(p['priority'] ?? 0), pct: scaled(p['percent']) })), s(promos[0]?.['stacking_mode']) || 'COMPOUNDING', cap, cost, perms.includes('override_price'))
      final = res.final
      applied = res.applied
      capped = res.capped
      floored = res.floored
    }
    const amountCents = (stringToCents(ln.qty_tui) ?? 0n) * final
    total += amountCents
    const row: Record<string, unknown> = {
      item: ln.item,
      qty_tui: ln.qty_tui,
      unit_price: String(final),
      amount: `${amountCents / 100n}${amountCents % 100n === 0n ? '' : `.${String(amountCents % 100n).padStart(2, '0')}`}`,
      rule: base.rule ? s(base.rule['title']) : null,
      promotions: applied,
      capped,
      floored,
    }
    if (perms.includes('view_cost_margin')) row['cost'] = cost === null ? null : String(cost)
    out.push(row)
  }
  return { lines: out, total: `${total / 100n}${total % 100n === 0n ? '' : `.${String(total % 100n).padStart(2, '0')}`}` }
}

const RT = 'vita_erp.modules.retail.api.retail_api.'

export function retailHandlers(): Record<string, Handler> {
  return {
    [`${RT}price_for_order`]: price,
    [`${RT}simulate_order`]: (a) => ({ ...price(a), simulated: true }),
    [`${RT}my_accumulation`]: (a) => {
      check('mod_retail', 'read')
      const db = load()
      const program = rows(db, DT.promotion).find((p) => p.name === s(a['program']))
      if (!program) return fail('ERR_NOT_FOUND', 404, `program ${s(a['program'])} not found`)
      const parsed = JSON.parse(s(program['accumulation_tiers_json']) || '[]') as unknown
      const tiersRaw = Array.isArray(parsed) ? parsed : ((parsed as { tiers?: unknown[] }).tiers ?? [])
      const items = Array.isArray(parsed) ? null : ((parsed as { items?: string[] }).items ?? null)
      const lines = INVOICE_LINES[s(a['customer'])] ?? []
      const part = new Set(items && items.length > 0 ? items : lines.map((l) => l.sku))
      let bags = 0
      const skipped: string[] = []
      for (const l of lines) {
        if (!part.has(l.sku)) continue
        const f = BAG_FACTOR[l.sku]
        if (f === undefined) {
          if (!skipped.includes(l.sku)) skipped.push(l.sku)
          continue
        }
        bags += (l.ret ? -1 : 1) * l.qty * f
      }
      bags = Math.max(bags, 0)
      const tiers = (tiersRaw as { name: string; min_bags: string }[]).filter((t) => bags >= Number(t.min_bags)).sort((x, y) => Number(y.min_bags) - Number(x.min_bags))
      return { customer: s(a['customer']), program: s(a['program']), bags: String(bags), tier: tiers[0]?.name ?? null, skipped_skus: skipped }
    },
  }
}
