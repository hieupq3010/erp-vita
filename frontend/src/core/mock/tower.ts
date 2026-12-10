/**
 * Mock tender_moq.tower (chỉ phần màn hợp đồng thầu và rổ gom MOQ): chi tiết hợp đồng + hạn mức,
 * rổ lưu dòng, khoá rổ theo dòng đã lưu, mô phỏng và ghi sổ chi phí chung (Largest Remainder).
 * Số lượng/tiền là chuỗi, tính bằng BigInt; mô phỏng không ghi DB.
 */
import { check, DT, fail, find, insert, load, rows, s, save, stamp, type Args, type Doc, type Handler } from './db'

const T = 'vita_erp.modules.tender_moq.api.tower.'
const LINE_DT = 'Vita Purchase Pool Line'
const LEDGER_DT = 'Vita Purchase Pool Cost Entry'
const ANNEX_DT = 'Vita Tender Annex'
const MODULE = 'mod_tender_moq'

/** Thập phân hữu hạn dạng BigInt có thang 3 (đủ cho SL/tiền của mock). */
const SCALE = 1000n
export function dec(raw: unknown, what: string): bigint {
  const t = s(raw).trim() || '0'
  const m = /^(-?)(\d+)(?:\.(\d{1,3}))?$/.exec(t)
  if (!m) return fail('ERR_INVALID_INPUT', 400, `${what} is not a number`)
  const v = BigInt(m[2] ?? '0') * SCALE + BigInt((m[3] ?? '').padEnd(3, '0') || '0')
  return m[1] === '-' ? -v : v
}
export function str(v: bigint): string {
  const neg = v < 0n
  const a = neg ? -v : v
  const whole = (a / SCALE).toString()
  const frac = (a % SCALE).toString().padStart(3, '0').replace(/0+$/, '')
  return `${neg ? '-' : ''}${whole}${frac ? `.${frac}` : ''}`
}
export const pct = (num: bigint, den: bigint): string => (den <= 0n ? '0' : str((num * 100n * SCALE) / den))

function quotaOf(t: Doc, called: bigint): Record<string, string> {
  const effective = dec(t['won_qty'], 'won_qty') + dec(t['amended_delta'], 'amended_delta')
  const max = (effective * (100n * SCALE + dec(t['tolerance_percent'], 'tolerance_percent'))) / (100n * SCALE)
  return {
    effective: str(effective),
    max_allowed: str(max),
    remaining_base: str(effective - called),
    remaining_max: str(max - called),
    usage_pct: pct(called, effective),
    tolerance_used: str(called > effective ? called - effective : 0n),
  }
}

const toneOf = (usage: string): string => (Number(usage) >= 100 ? 'danger' : Number(usage) >= 80 ? 'warning' : 'success')

function contract(a: Args): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const t = find(db, DT.tender, s(a['tender']))
  const called = dec(t['called_qty'], 'called_qty')
  const q = quotaOf(t, called)
  return {
    name: t.name,
    tender_name: s(t['tender_name']),
    customer: s(t['customer']),
    status: s(t['status']),
    won_qty: str(dec(t['won_qty'], 'won_qty')),
    amended_delta: str(dec(t['amended_delta'], 'amended_delta')),
    tolerance_percent: str(dec(t['tolerance_percent'], 'tolerance_percent')),
    called_qty: str(called),
    quota: q,
    tone: toneOf(q['usage_pct'] ?? '0'),
    call_offs: rows(db, DT.callOff)
      .filter((c) => c['tender'] === t.name)
      .map((c) => ({ name: c.name, qty: str(dec(c['qty'], 'qty')), delivery_date: s(c['delivery_date']), status: s(c['status']) })),
    annexes: rows(db, ANNEX_DT)
      .filter((x) => x['tender'] === t.name)
      .map((x) => ({ name: x.name, annex_no: s(x['annex_no']), delta_qty: s(x['delta_qty']), signed_on: x['signed_on'] ? s(x['signed_on']) : null, note: s(x['note']), by: s(x.owner) })),
  }
}

function annexSim(a: Args, write: boolean): Record<string, unknown> {
  check(MODULE, write ? 'write' : 'read')
  const db = load()
  const t = find(db, DT.tender, s(a['tender']))
  const delta = dec(a['delta_qty'], 'delta_qty')
  const called = dec(t['called_qty'], 'called_qty')
  const next: Doc = { ...t, amended_delta: str(dec(t['amended_delta'], 'amended_delta') + delta) }
  const eff = dec(next['won_qty'], 'won_qty') + dec(next['amended_delta'], 'amended_delta')
  if (eff < called) fail('ERR_INVALID_INPUT', 409, 'annex would reduce quota below called qty')
  if (write) {
    t['amended_delta'] = next['amended_delta']
    insert(db, ANNEX_DT, { tender: t.name, annex_no: s(a['annex_no']), delta_qty: str(delta), signed_on: s(a['signed_on']), note: s(a['note']) }, check(MODULE, 'write'))
    save(db)
    return { name: t.name, amended_delta: s(t['amended_delta']) }
  }
  return { simulated: true, amended_delta: s(next['amended_delta']), ...quotaOf(next, called) }
}

// ---------------- Rổ gom MOQ ----------------

interface Line { name: string; participant: string; participant_type: string; commitment_status: string; item: string; qty: string; fob_value: string; weight_kg: string; volume_cbm: string }

export const linesOf = (pool: string): Doc[] => rows(load(), LINE_DT).filter((l) => l['pool'] === pool)
const counted = (l: Doc): boolean => l['commitment_status'] !== 'WITHDRAWN' && !(l['participant_type'] === 'EXTERNAL_PARTNER' && !['CONFIRMED', 'DEPOSITED'].includes(s(l['commitment_status'])))

export function totals(lines: Doc[]): { qty: bigint; value: bigint } {
  const on = lines.filter(counted)
  return { qty: on.reduce((x, l) => x + dec(l['qty'], 'qty'), 0n), value: on.reduce((x, l) => x + dec(l['fob_value'], 'fob_value'), 0n) }
}

export function reasonsOf(p: Doc, lines: Doc[]): string[] {
  const t = totals(lines)
  const why: string[] = []
  if (p['pool_type'] === 'CO_PURCHASE') {
    if (s(p['importer_entity_name']).trim() === '') why.push('MISSING_IMPORTER_ENTITY')
    if (lines.some((l) => l['participant_type'] === 'EXTERNAL_PARTNER' && !['CONFIRMED', 'DEPOSITED'].includes(s(l['commitment_status'])))) why.push('PARTNER_NOT_CONFIRMED')
  }
  const moqOk = t.qty >= dec(p['moq_qty'], 'moq_qty') && t.value >= dec(p['mov_amount'], 'mov_amount')
  if (!moqOk && p['exception_approved'] !== 1) why.push('MOQ_NOT_MET')
  return why
}

function ledgerOf(pool: string): Doc[] {
  return rows(load(), LEDGER_DT).filter((e) => e['pool'] === pool)
}

function poolRow(p: Doc): Record<string, unknown> {
  const t = totals(linesOf(p.name))
  const moq = dec(p['moq_qty'], 'moq_qty')
  const mov = dec(p['mov_amount'], 'mov_amount')
  return {
    name: p.name,
    pool_type: s(p['pool_type']),
    importer: s(p['importer_entity_name']),
    locked: p['locked'] === 1,
    moq_qty: str(moq),
    mov_amount: str(mov),
    qty: str(t.qty),
    value: str(t.value),
    moq_pct: pct(t.qty, moq),
    mov_pct: pct(t.value, mov),
  }
}

function basket(a: Args): Record<string, unknown> {
  check(MODULE, 'read')
  const p = find(load(), DT.pool, s(a['pool']))
  const lines = linesOf(p.name)
  const why = reasonsOf(p, lines)
  const ledger = ledgerOf(p.name)
  return {
    ...poolRow(p),
    can_lock: why.length === 0,
    lock_reasons: why,
    exception_approved: p['exception_approved'] === 1,
    lines: lines.map((l) => ({
      name: l.name,
      participant: s(l['participant']),
      participant_type: s(l['participant_type']),
      commitment_status: s(l['commitment_status']),
      item: s(l['item']),
      qty: s(l['qty']),
      fob_value: s(l['fob_value']),
      weight_kg: s(l['weight_kg']),
      volume_cbm: s(l['volume_cbm']),
      landed_total: str(ledger.reduce((x, e) => x + dec(((e['allocations'] ?? {}) as Record<string, string>)[l.name], 'alloc'), 0n)),
    })),
    ledger: ledger.map((e) => ({ name: e.name, cost_type: s(e['cost_type']), amount: s(e['amount']), method: s(e['method']), posted_on: s(e['posted_on']), allocations: e['allocations'] ?? {} })),
  }
}

function parseLines(v: unknown): Line[] {
  const d = typeof v === 'string' ? (v.trim() === '' ? [] : (JSON.parse(v) as unknown)) : v
  return Array.isArray(d) ? (d as Line[]) : []
}

function saveLines(a: Args): Record<string, unknown> {
  const user = check(MODULE, 'write')
  const db = load()
  const p = find(db, DT.pool, s(a['pool']))
  if (p['locked'] === 1) fail('ERR_INVALID_INPUT', 409, 'pool is locked')
  if (rows(db, LEDGER_DT).some((e) => e['pool'] === p.name)) fail('ERR_INVALID_INPUT', 409, 'pool has ledger entries')
  const keep = rows(db, LINE_DT).filter((l) => l['pool'] !== p.name)
  db.docs[LINE_DT] = keep
  const incoming = parseLines(a['lines'])
  for (const l of incoming) insert(db, LINE_DT, { ...l, pool: p.name }, user)
  save(db)
  return { lines: incoming.length }
}

/** Largest Remainder trên số nguyên: tổng phân bổ luôn bằng tổng gốc. */
function allocate(amount: bigint, weights: bigint[]): bigint[] {
  const sum = weights.reduce((x, w) => x + w, 0n)
  if (sum <= 0n) return fail('ERR_INVALID_INPUT', 400, 'no basis to allocate')
  const base = weights.map((w) => (amount * w) / sum)
  const rem = weights.map((w, i) => ({ i, r: (amount * w) % sum }))
  let left = amount - base.reduce((x, b) => x + b, 0n)
  for (const { i } of rem.sort((x, y) => (y.r === x.r ? x.i - y.i : y.r > x.r ? 1 : -1))) {
    if (left <= 0n) break
    base[i] = (base[i] ?? 0n) + 1n
    left -= 1n
  }
  return base
}

const BASIS: Record<string, string> = { FOB_VALUE: 'fob_value', WEIGHT: 'weight_kg', CBM: 'volume_cbm' }

function costSim(a: Args, write: boolean): Record<string, unknown> {
  const user = check(MODULE, write ? 'write' : 'read')
  const db = load()
  const p = find(db, DT.pool, s(a['pool']))
  const method = s(a['method']) || 'WEIGHT'
  const key = BASIS[method]
  if (key === undefined) return fail('ERR_INVALID_INPUT', 400, 'invalid method')
  const amountText = s(a['amount']).trim()
  if (!/^\d+$/.test(amountText)) fail('ERR_INVALID_INPUT', 400, 'amount must be a positive integer (VND)')
  const amount = BigInt(amountText)
  if (amount <= 0n) fail('ERR_INVALID_INPUT', 400, 'amount must be > 0')
  const lines = linesOf(p.name).filter(counted)
  const parts = allocate(amount, lines.map((l) => dec(l[key], key)))
  const allocations = lines.map((l, i) => ({ line: l.name, participant: s(l['participant']), amount: String(parts[i] ?? 0n) }))
  if (write) {
    const alloc: Record<string, string> = {}
    for (const x of allocations) alloc[x.line] = x.amount
    insert(db, LEDGER_DT, { pool: p.name, cost_type: s(a['cost_type']), amount: amountText, method, posted_on: stamp(db).slice(0, 10), allocations: alloc }, user)
    save(db)
    return { name: p.name, allocated_total: String(parts.reduce((x, v) => x + v, 0n)) }
  }
  return { simulated: true, amount: amountText, method, allocated_total: String(parts.reduce((x, v) => x + v, 0n)), allocations }
}

function lockSaved(a: Args): Record<string, unknown> {
  check(MODULE, 'lock_unlock')
  const db = load()
  const p = find(db, DT.pool, s(a['pool']))
  if (p['locked'] === 1) return { locked: true, reasons: [] }
  const why = reasonsOf(p, linesOf(p.name))
  if (why.length === 0) {
    p['locked'] = 1
    save(db)
  }
  return { locked: why.length === 0, reasons: why }
}

export function towerHandlers(): Record<string, Handler> {
  return {
    [`${T}contract_detail`]: contract,
    [`${T}simulate_annex`]: (a) => annexSim(a, false),
    [`${T}add_annex`]: (a) => annexSim(a, true),
    [`${T}pool_list`]: () => {
      check(MODULE, 'read')
      return rows(load(), DT.pool).map(poolRow)
    },
    [`${T}pool_basket`]: basket,
    [`${T}save_pool_lines`]: saveLines,
    [`${T}simulate_landed_cost`]: (a) => costSim(a, false),
    [`${T}post_landed_cost`]: (a) => costSim(a, true),
    [`${T}lock_pool_saved`]: lockSaved,
  }
}
