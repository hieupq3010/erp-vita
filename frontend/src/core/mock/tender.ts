/**
 * Mock mod_tender_moq: hạn mức thầu (hard block + biên độ), giữ chỗ FEFO theo Date + CO/CQ tại ngày giao,
 * lead time SLA, khoá rổ MOQ/co-purchase.
 */
import { allocateFefo, batches, type MockLot } from './inventory'
import { check, DT, dayOffset, fail, find, insert, load, s, save, WAREHOUSE, type Args, type Db, type Doc, type Handler } from './db'

const T = 'vita_erp.modules.tender_moq.api.tender_moq.'
const DAYS_PER_MONTH = 30.4375

function num(raw: unknown, what: string): number {
  const n = Number(s(raw) || '0')
  if (!Number.isFinite(n)) return fail('ERR_INVALID_INPUT', 400, `${what} is not a number`)
  return n
}

function isoMs(text: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (!m) return fail('ERR_INVALID_INPUT', 400, `invalid isoformat string: ${text}`)
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

const day = (ms: number): string => new Date(ms).toISOString().slice(0, 10)

/** Mirror contract_quota.check_call_off (số lượng thầu: Float ở DocType, mock dùng số nguyên/thập phân ngắn). */
function quota(t: Doc, qty: number): Record<string, unknown> {
  if (qty <= 0) fail('ERR_INVALID_INPUT', 400, 'invalid quota inputs')
  const effective = Number(t['won_qty']) + Number(t['amended_delta'])
  const max = (effective * (100 + Number(t['tolerance_percent']))) / 100
  const total = Number(t['called_qty']) + qty
  if (total > max) fail('ERR_TENDER_QUOTA_EXCEEDED', 409, `call-off ${total} exceeds max allowed ${max}`)
  return { effective_won_qty: String(effective), max_allowed_qty: String(max), total_after: String(total), uses_tolerance: total > effective }
}

/** Mirror shelf_life_fefo.evaluate_batch. */
function reasons(l: MockLot, req: { delivery: string; minMonths: number; minRatio: number; full: boolean }): string[] {
  const out: string[] = []
  const days = (isoMs(l.expiry_date) - isoMs(req.delivery)) / 86_400_000
  if (days <= 0) out.push('EXPIRED_AT_DELIVERY')
  if (req.minMonths > 0 && days / DAYS_PER_MONTH < req.minMonths) out.push('EXPIRY_BELOW_MONTHS')
  if (req.minRatio > 0) {
    const total = (isoMs(l.expiry_date) - isoMs(l.manufacturing_date)) / 86_400_000
    if ((total > 0 ? days / total : 0) < req.minRatio) out.push('EXPIRY_BELOW_RATIO')
  }
  if (req.full) {
    if (l.custom_co_status !== 'VERIFIED') out.push('MISSING_CO')
    if (l.custom_cq_status !== 'VERIFIED') out.push('MISSING_CQ')
    if (l.custom_registration_number.trim() === '') out.push('MISSING_REG_NO')
  }
  return out
}

function parseJson(v: unknown): Record<string, unknown> {
  if (typeof v === 'string') return v.trim() === '' ? {} : (JSON.parse(v) as Record<string, unknown>)
  return (v ?? {}) as Record<string, unknown>
}

function reserveStock(a: Args, write: boolean): Record<string, unknown> {
  const user = check('mod_tender_moq', write ? 'create' : 'read')
  const db = load()
  const item = s(a['item'])
  const qty = num(a['qty'], 'qty')
  if (qty <= 0) fail('ERR_INVALID_INPUT', 400, 'qty must be > 0')
  const r = parseJson(a['requirement'])
  const req = { delivery: s(a['delivery_date']), minMonths: num(r['min_months'], 'min_months'), minRatio: num(r['min_ratio'], 'min_ratio'), full: r['require_full_compliance'] !== false }
  isoMs(req.delivery)
  const rejected: Record<string, string[]> = {}
  for (const l of batches(db)) {
    if (l.item !== item) continue
    const why = reasons(l, req)
    if (why.length > 0) rejected[`${l.name}|${WAREHOUSE}`] = why
  }
  const res = allocateFefo(db, item, qty, (l) => reasons(l, req).length === 0)
  const taken = res.allocations.reduce((sum, x) => sum + x.qty, 0)
  if (write) {
    const who = s(r['reserved_for']) || user
    for (const al of res.allocations) {
      insert(db, DT.reservation, { item, warehouse: WAREHOUSE, qty: al.qty, lot_id: al.lot.name, expiry_date: al.lot.expiry_date, reserved_for: who, status: 'RESERVED' }, user)
    }
    save(db)
  }
  return {
    simulated: !write,
    reserved_qty: String(taken),
    shortage: String(res.shortage),
    material_request_qty: String(res.shortage),
    allocations: res.allocations.map((x) => ({ batch: x.lot.name, warehouse: WAREHOUSE, qty: String(x.qty) })),
    rejected,
  }
}

/** Mirror lead_time_sla.evaluate_sla. */
function leadTime(db: Db, a: Args): Record<string, unknown> {
  const parts = ['production', 'transit_sea', 'transit_air', 'customs_qc', 'internal_buffer'].map((k) => Math.trunc(num(a[k], k)))
  if (parts.some((v) => v < 0)) fail('ERR_INVALID_INPUT', 400, 'lead time components must be >= 0')
  const [prod = 0, sea = 0, air = 0, qc = 0, buf = 0] = parts
  const required = isoMs(s(a['required_date']))
  const now = isoMs(dayOffset(db, 0))
  const latestSea = required - (prod + sea + qc + buf) * 86_400_000
  const latestAir = required - (prod + air + qc + buf) * 86_400_000
  const slackSea = (latestSea - now) / 86_400_000
  const slackAir = (latestAir - now) / 86_400_000
  let level = 'RED'
  let mode = 'LOCAL'
  if (slackSea >= 7) [level, mode] = ['GREEN', 'SEA']
  else if (slackSea >= 0) [level, mode] = ['YELLOW', 'SEA']
  else if (slackAir >= 0) mode = 'AIR'
  return {
    level,
    slack_sea: slackSea,
    slack_air: slackAir,
    latest_po_sea: day(latestSea),
    latest_po_air: day(latestAir),
    recommended_mode: mode,
    needs_exception_approval: level === 'RED' && mode === 'AIR',
    suggest_extension_request: level === 'RED' && mode === 'LOCAL',
  }
}

/** Mirror moq_copurchase.can_lock_pool + moq_met. */
function lockPool(a: Args): Record<string, unknown> {
  check('mod_tender_moq', 'lock_unlock')
  const db = load()
  const pool = find(db, DT.pool, s(a['pool']))
  if (pool['locked'] === 1) return { name: pool.name, locked: true, reasons: [] }
  const lines = (parseLines(a['lines']) as { participant_type?: string; commitment_status?: string }[])
  const moqOk = a['total_qty'] !== undefined && a['total_qty'] !== null && num(a['total_qty'], 'total_qty') >= Number(pool['moq_qty']) && num(a['total_amount'], 'total_amount') >= Number(pool['mov_amount'])
  const why: string[] = []
  if (pool['pool_type'] === 'CO_PURCHASE') {
    if (s(pool['importer_entity_name']).trim() === '') why.push('MISSING_IMPORTER_ENTITY')
    if (lines.some((l) => l.participant_type === 'EXTERNAL_PARTNER' && !['CONFIRMED', 'DEPOSITED'].includes(s(l.commitment_status)))) why.push('PARTNER_NOT_CONFIRMED')
  }
  if (!moqOk && pool['exception_approved'] !== 1) why.push('MOQ_NOT_MET')
  const ok = why.length === 0
  if (ok) {
    pool['locked'] = 1
    save(db)
  }
  return { name: pool.name, locked: ok, reasons: why }
}

function parseLines(v: unknown): unknown[] {
  const d = typeof v === 'string' ? (v.trim() === '' ? [] : (JSON.parse(v) as unknown)) : v
  return Array.isArray(d) ? d : []
}

export function tenderHandlers(): Record<string, Handler> {
  return {
    [`${T}simulate_call_off`]: (a) => {
      check('mod_tender_moq', 'read')
      return quota(find(load(), DT.tender, s(a['tender'])), num(a['qty'], 'qty'))
    },
    [`${T}create_call_off`]: (a) => {
      const user = check('mod_tender_moq', 'create')
      const db = load()
      const t = find(db, DT.tender, s(a['tender']))
      const res = quota(t, num(a['qty'], 'qty'))
      isoMs(s(a['delivery_date']))
      const doc = insert(db, DT.callOff, { tender: t.name, qty: num(a['qty'], 'qty'), delivery_date: s(a['delivery_date']), status: 'Open' }, user)
      t['called_qty'] = Number(res['total_after'])
      save(db)
      return { name: doc.name, ...res }
    },
    [`${T}cancel_call_off`]: (a) => {
      check('mod_tender_moq', 'cancel')
      const db = load()
      const co = find(db, DT.callOff, s(a['name']))
      if (['Cancelled', 'Closed'].includes(s(co['status']))) fail('ERR_INVALID_INPUT', 400, `call-off is ${s(co['status'])}`)
      const t = find(db, DT.tender, s(co['tender']))
      t['called_qty'] = Math.max(0, Number(t['called_qty']) - Number(co['qty']))
      co['status'] = 'Cancelled'
      save(db)
      return { name: co.name, status: 'Cancelled', called_qty: String(t['called_qty']) }
    },
    [`${T}reserve_stock`]: (a) => reserveStock(a, true),
    [`${T}simulate_reserve_stock`]: (a) => reserveStock(a, false),
    [`${T}lead_time_status`]: (a) => {
      check('mod_tender_moq', 'read')
      return leadTime(load(), a)
    },
    [`${T}lock_pool`]: lockPool,
  }
}
