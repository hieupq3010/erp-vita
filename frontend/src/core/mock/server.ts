/**
 * Server giả cho dev/E2E (VITE_MOCK=1). Mô phỏng hợp đồng backend thật:
 * - phương thức whitelisted dưới /api/method/vita_erp.modules.<mod>.api.<file>.<fn> (mỗi module một file mock)
 * - REST chuẩn Frappe (/api/resource) cho danh sách/chi tiết.
 * Dữ liệu lưu ở localStorage (mỗi context Playwright là một DB riêng) để sống sót qua page.goto.
 */
import { ApiError } from '../apiError'
import { needsApproval, quotationTotals, stringToCents, sumLines, validateLine } from '../money'
import { accountingHandlers } from './accounting'
import { approvalHandlers, createApproval, OPEN } from './approvals'
import {
  check, comment, DEFAULT_LEVELS, DT, effectiveModules, fail, find, insert, ITEMS, load, moduleOfDoctype, mockBootstrap, permsFor, PURCHASE_THRESHOLD,
  requireModule, rows, s, save, setModuleFlag, today, USERS, WAREHOUSE, currentUser, type Args, type Db, type Doc, type Handler,
} from './db'
import { hrmHandlers } from './hrm'
import { batches, inventoryHandlers, reservedQty } from './inventory'
import { MOCK_CUSTOMERS, retailHandlers } from './retail'
import { parityHandlers } from './parity'
import { tenderHandlers } from './tender'
import { hubHandlers } from './hub'
import { towerHandlers } from './tower'

export { mockBootstrap }

// ---------------- Lines ----------------

type Line = Record<string, string>

function parseLines(raw: unknown): Line[] {
  let data: unknown = raw
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw || '[]')
    } catch {
      return fail('ERR_INVALID_LINE', 400, 'invalid lines_json')
    }
  }
  if (!Array.isArray(data)) return fail('ERR_INVALID_LINE', 400, 'lines must be a list')
  return data.map((r) => {
    const o: Line = {}
    for (const [k, v] of Object.entries(r as Record<string, unknown>)) {
      if (typeof v === 'number') fail('ERR_INVALID_LINE', 400, `${k}: float not allowed, use str`)
      o[k] = String(v ?? '')
    }
    return o
  })
}

function validateAll(lines: Line[]): void {
  lines.forEach((l, i) => {
    const e = validateLine({ qty: l['qty'] ?? '', unit_price: l['unit_price'] ?? '', discount: l['discount'] ?? '0', tax_rate: l['tax_rate'] ?? '0' })
    if (e !== null) fail('ERR_INVALID_LINE', 400, `dòng ${i + 1}: ${e}`)
  })
}

function toMoneyLine(l: Line): { qty: string; unit_price: string; tax_rate: string } {
  return { qty: l['qty'] ?? '', unit_price: l['unit_price'] ?? '', tax_rate: l['tax_rate'] ?? '0' }
}

function checkBelowCost(lines: Line[], user: string): void {
  if (permsFor(user, 'mod_sales').includes('override_price')) return
  for (const l of lines) {
    const item = ITEMS.find((i) => i.item_code === l['item'])
    const price = stringToCents(l['unit_price'] ?? '')
    const cost = item ? stringToCents(item.valuation_rate) : null
    if (item && price !== null && cost !== null && price < cost) fail('ERR_QUOTATION', 400, `price below cost for ${item.item_code} needs override_price`)
  }
}

function available(db: Db, item: string): number {
  const base = ITEMS.find((i) => i.item_code === item)?.actual_qty ?? 0
  return base - reservedQty(db, item)
}

function transition(doc: Doc, from: readonly string[], to: string, event: string): void {
  if (!from.includes(String(doc['status']))) fail('ERR_BAD_TRANSITION', 409, `cannot ${event} from ${String(doc['status'])}`)
  doc['status'] = to
}

// ---------------- Method table ----------------

const P = 'vita_erp.modules.purchase.api.endpoints.'
const S = 'vita_erp.modules.sales.api.sales_api.'
const C = 'vita_erp.modules.contracts.api.endpoints.'
const CORE = 'vita_erp.vita_core.frappe_api.'

const HANDLERS: Record<string, Handler> = {
  ...approvalHandlers(),
  ...inventoryHandlers(),
  ...accountingHandlers(),
  ...retailHandlers(),
  ...hrmHandlers(),
  ...tenderHandlers(),
  ...towerHandlers(),
  ...hubHandlers(),
  ...parityHandlers(),

  // ---- core ----
  /** Chỉ System Manager (action lock_unlock của mod_core). Phụ thuộc cứng áp ở effectiveModules. */
  [`${CORE}set_module`]: (a) => {
    check('mod_core', 'lock_unlock')
    const module = s(a['module'])
    if (module === 'mod_core' && !(a['enabled'] === true || a['enabled'] === 1 || a['enabled'] === '1')) fail('ERR_CORE_MODULE_LOCKED', 400, 'mod_core cannot be disabled')
    setModuleFlag(module, a['enabled'] === true || a['enabled'] === 1 || a['enabled'] === '1')
    return effectiveModules()
  },

  // ---- purchase ----
  [`${P}create_request`]: (a) => {
    const user = check('mod_purchase', 'create')
    const lines = parseLines(a['lines_json'])
    validateAll(lines)
    const db = load()
    const total = sumLines(lines.map((l) => ({ qty: l['qty'] ?? '', unit_price: l['unit_price'] ?? '', discount: l['discount'] ?? '0' })))
    const doc = insert(db, DT.purchase, { title: s(a['title']), supplier: s(a['supplier']), lines_json: JSON.stringify(lines), total, status: 'Draft' }, user)
    comment(db, DT.purchase, doc.name, user, 'Tạo yêu cầu mua hàng')
    save(db)
    return { name: doc.name, total, status: 'Draft' }
  },
  [`${P}submit_request`]: (a) => {
    const user = check('mod_purchase', 'submit')
    const db = load()
    const doc = find(db, DT.purchase, s(a['name']))
    transition(doc, ['Draft'], 'Pending Approval', 'submit')
    if (needsApproval(s(doc['total']), PURCHASE_THRESHOLD)) {
      if (effectiveModules()['mod_approvals'] === true) createApproval(db, DT.purchase, doc.name, s(doc['total']), user, DEFAULT_LEVELS, 48)
      comment(db, DT.purchase, doc.name, user, 'Gửi duyệt (tổng đạt ngưỡng)')
    } else {
      doc['status'] = 'Approved'
      comment(db, DT.purchase, doc.name, user, 'Tự duyệt (dưới ngưỡng)')
    }
    save(db)
    return { name: doc.name, status: doc['status'] }
  },
  [`${P}reopen_request`]: (a) => {
    const user = check('mod_purchase', 'write')
    const db = load()
    const doc = find(db, DT.purchase, s(a['name']))
    transition(doc, ['Rejected'], 'Draft', 'reopen')
    comment(db, DT.purchase, doc.name, user, 'Mở lại để chỉnh sửa')
    save(db)
    return { name: doc.name, status: doc['status'] }
  },

  // ---- sales ----
  [`${S}simulate_quotation`]: (a) => {
    check('mod_sales', 'read')
    const lines = parseLines(a['lines'])
    validateAll(lines)
    return { ...quotationTotals(lines.map(toMoneyLine), Number(a['tax_inclusive'] ?? 0) === 1), simulated: true }
  },
  [`${S}create_quotation`]: (a) => {
    const user = check('mod_sales', 'create')
    const lines = parseLines(a['lines'])
    if (lines.length === 0) fail('ERR_QUOTATION', 400, 'quotation needs at least one line')
    validateAll(lines)
    checkBelowCost(lines, user)
    const inclusive = Number(a['tax_inclusive'] ?? 0) === 1
    const t = quotationTotals(lines.map(toMoneyLine), inclusive)
    const db = load()
    const doc = insert(db, DT.sales, { customer: s(a['customer']), tax_inclusive: inclusive ? 1 : 0, lines_json: JSON.stringify(lines), total: t.total, status: 'Draft' }, user)
    comment(db, DT.sales, doc.name, user, 'Tạo báo giá')
    save(db)
    return { name: doc.name, status: 'Draft', total: t.total }
  },
  [`${S}update_quotation`]: (a) => {
    const user = check('mod_sales', 'write')
    const db = load()
    const doc = find(db, DT.sales, s(a['name']))
    if (!['Draft', 'Rejected'].includes(s(doc['status']))) fail('ERR_BAD_TRANSITION', 409, `cannot edit quotation in status ${s(doc['status'])}`)
    const lines = parseLines(a['lines'])
    validateAll(lines)
    checkBelowCost(lines, user)
    const inclusive = Number(a['tax_inclusive'] ?? 0) === 1
    const t = quotationTotals(lines.map(toMoneyLine), inclusive)
    Object.assign(doc, { lines_json: JSON.stringify(lines), tax_inclusive: inclusive ? 1 : 0, total: t.total, status: 'Draft' })
    save(db)
    return { name: doc.name, status: 'Draft', total: t.total }
  },
  [`${S}submit_quotation`]: (a) => {
    const user = check('mod_sales', 'submit')
    const db = load()
    const doc = find(db, DT.sales, s(a['name']))
    transition(doc, ['Draft'], 'Pending Approval', 'submit')
    if (effectiveModules()['mod_approvals'] === true) createApproval(db, DT.sales, doc.name, s(doc['total']), user, DEFAULT_LEVELS, 48)
    comment(db, DT.sales, doc.name, user, 'Gửi duyệt báo giá')
    save(db)
    return { name: doc.name, status: doc['status'], reason: 'approval requested' }
  },
  [`${S}confirm_quotation`]: (a) => {
    const user = check('mod_sales', 'submit')
    const db = load()
    const doc = find(db, DT.sales, s(a['name']))
    transition(doc, ['Approved'], 'Confirmed', 'confirm')
    const need = new Map<string, number>()
    for (const l of parseLines(doc['lines_json'])) need.set(s(l['item']), (need.get(s(l['item'])) ?? 0) + Number(l['qty']))
    for (const [item, qty] of need) {
      if (available(db, item) < qty) fail('ERR_INSUFFICIENT_STOCK', 409, `không đủ tồn khả dụng cho ${item}`)
    }
    for (const [item, qty] of need) {
      insert(db, DT.reservation, { item, warehouse: WAREHOUSE, qty, reserved_for: doc.name, status: 'RESERVED' }, user)
    }
    comment(db, DT.sales, doc.name, user, 'Xác nhận đơn bán, giữ chỗ tồn kho')
    save(db)
    return { name: doc.name, status: 'Confirmed' }
  },
  [`${S}cancel_quotation`]: (a) => {
    const user = check('mod_sales', 'cancel')
    const db = load()
    const doc = find(db, DT.sales, s(a['name']))
    transition(doc, ['Draft', 'Pending Approval', 'Approved', 'Confirmed'], 'Cancelled', 'cancel')
    let released = 0
    for (const r of rows(db, DT.reservation)) {
      if (r['reserved_for'] === doc.name && r['status'] === 'RESERVED') {
        r['status'] = 'RELEASED'
        released += 1
      }
    }
    for (const r of rows(db, DT.approval)) {
      if (r['ref_name'] === doc.name && OPEN.includes(s(r['status']))) r['status'] = 'REJECTED'
    }
    comment(db, DT.sales, doc.name, user, `Huỷ; giải phóng ${released} giữ chỗ tồn kho`)
    save(db)
    return { name: doc.name, status: 'Cancelled', released }
  },

  // ---- contracts ----
  [`${C}create_contract`]: (a) => {
    const user = check('mod_contracts', 'create')
    const value = s(a['value'])
    const cents = stringToCents(value)
    if (cents === null || cents < 0n) fail('ERR_INVALID_CONTRACT', 400, 'value must be a non-negative finite Decimal')
    const start = s(a['start_date'])
    const end = s(a['end_date'])
    if (start === '') fail('ERR_INVALID_CONTRACT', 400, 'start_date is required')
    if (end !== '' && end < start) fail('ERR_INVALID_CONTRACT', 400, 'end_date must not be before start_date')
    const db = load()
    const doc = insert(db, DT.contract, { title: s(a['title']), party: s(a['party']), value, start_date: start, end_date: end === '' ? null : end, status: 'Draft' }, user)
    comment(db, DT.contract, doc.name, user, 'Tạo hợp đồng')
    save(db)
    return { name: doc.name, status: 'Draft' }
  },
  [`${C}activate_contract`]: (a) => {
    const user = check('mod_contracts', 'write')
    const db = load()
    const doc = find(db, DT.contract, s(a['name']))
    const end = s(doc['end_date'])
    if (end !== '' && end < today(db)) fail('ERR_INVALID_CONTRACT', 400, 'cannot activate an already expired contract')
    transition(doc, ['Draft'], 'Active', 'activate')
    comment(db, DT.contract, doc.name, user, 'Kích hoạt hợp đồng')
    save(db)
    return { name: doc.name, status: 'Active' }
  },
  [`${C}terminate_contract`]: (a) => {
    const user = check('mod_contracts', 'write')
    const db = load()
    const doc = find(db, DT.contract, s(a['name']))
    transition(doc, ['Active'], 'Terminated', 'terminate')
    comment(db, DT.contract, doc.name, user, 'Chấm dứt hợp đồng')
    save(db)
    return { name: doc.name, status: 'Terminated' }
  },
}

export function mockMethod(path: string, args: Args): unknown {
  const h = HANDLERS[path]
  if (!h) throw new ApiError(404, 'ERR_NOT_FOUND', `method ${path} not found`)
  return h(args)
}

// ---------------- REST (/api/resource) ----------------

function visibleTo(doctype: string): void {
  const m = moduleOfDoctype(doctype)
  if (m === undefined) return
  requireModule(m)
  if (!permsFor(currentUser(), m).includes('read')) throw new ApiError(403, 'ERR_PERMISSION_DENIED', 'ERR_PERMISSION_DENIED')
}

export function mockList(doctype: string, filters: Readonly<Record<string, string>>): unknown[] {
  const m = moduleOfDoctype(doctype)
  if (m !== undefined && effectiveModules()[m] !== true) return [] // permission_query_conditions: "1=0"
  visibleTo(doctype)
  const db = load()
  if (doctype === 'Item') return ITEMS.map(({ item_code, item_name }) => ({ name: item_code, item_code, item_name }))
  if (doctype === 'Customer') return MOCK_CUSTOMERS
  if (doctype === 'Batch') return batches(db).filter((b) => Object.entries(filters).every(([k, v]) => s((b as unknown as Record<string, unknown>)[k]) === v))
  if (doctype === 'User') return Object.entries(USERS).map(([name, u]) => ({ name, full_name: name.split('@')[0], position: u.position }))
  if (doctype === 'Bin') {
    return ITEMS.map((i) => ({
      name: `${i.item_code}-${WAREHOUSE}`,
      item_code: i.item_code,
      item_name: i.item_name,
      warehouse: WAREHOUSE,
      actual_qty: i.actual_qty,
      reserved_qty: reservedQty(db, i.item_code),
    }))
  }
  return rows(db, doctype)
    .filter((r) => Object.entries(filters).every(([k, v]) => s(r[k]) === v))
    .sort((a, b) => Number(b['seq'] ?? 0) - Number(a['seq'] ?? 0))
}

export function mockGet(doctype: string, name: string): unknown {
  visibleTo(doctype)
  if (doctype === 'Batch') {
    const b = batches(load()).find((x) => x.name === name)
    if (!b) throw new ApiError(404, 'ERR_NOT_FOUND', `Batch ${name} not found`)
    return b
  }
  return find(load(), doctype, name)
}

// ---------------- Dev/E2E hooks ----------------

function runScheduler(): number {
  const db = load()
  let n = 0
  for (const c of rows(db, DT.contract)) {
    const end = s(c['end_date'])
    if (c['status'] === 'Active' && end !== '' && end < today(db)) {
      c['status'] = 'Expired'
      comment(db, DT.contract, c.name, 'Administrator', 'Scheduler: hợp đồng quá hạn -> Expired')
      n += 1
    }
  }
  save(db)
  return n
}

function advanceDays(n: number): void {
  const db = load()
  db.clockDays += n
  save(db)
}

function call(path: string, args: Args): { ok: true; value: unknown } | { ok: false; code: string; message: string } {
  try {
    return { ok: true, value: mockMethod(path, args) }
  } catch (e) {
    return e instanceof ApiError ? { ok: false, code: e.code, message: e.message } : { ok: false, code: 'ERR_UNKNOWN', message: String(e) }
  }
}

Object.assign(window, { __vitaMock: { runScheduler, advanceDays, call } })
