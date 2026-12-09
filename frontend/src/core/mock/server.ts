/**
 * Server giả cho dev/E2E (VITE_MOCK=1). Mô phỏng hợp đồng backend thật:
 * - phương thức whitelisted dưới /api/method/vita_erp.modules.<mod>.api.<file>.<fn>
 * - REST chuẩn Frappe (/api/resource) cho danh sách/chi tiết.
 * Dữ liệu lưu ở localStorage (mỗi context Playwright là một DB riêng) để sống sót qua page.goto.
 * Các hàm đánh dấu MOCK_ONLY chưa có ở backend: xem danh sách gap trong báo cáo.
 */
import { MODULE_IDS, type Bootstrap } from '../access'
import { ApiError } from '../apiError'
import { needsApproval, quotationTotals, stringToCents, sumLines, validateLine } from '../money'
import { DB_KEY, MODULES_KEY, USER_KEY } from './keys'

type Doc = Record<string, unknown> & { name: string }
interface Db {
  seq: Record<string, number>
  docs: Record<string, Doc[]>
  clockDays: number
}

const DT_PURCHASE = 'Vita Purchase Request'
const DT_SALES = 'Vita Sales Quotation'
const DT_CONTRACT = 'Vita Contract'
const DT_APPROVAL = 'Vita Approval Request'
const DT_DELEGATION = 'Vita Approval Delegation'
const DT_RESERVATION = 'Vita Stock Reservation'
const DT_COMMENT = 'Comment'

const PURCHASE_THRESHOLD = '5000000'
const WAREHOUSE = 'Kho chính'
const PREFIX: Record<string, string> = {
  [DT_PURCHASE]: 'PR',
  [DT_SALES]: 'SQ',
  [DT_CONTRACT]: 'CT',
  [DT_APPROVAL]: 'AR',
  [DT_DELEGATION]: 'DEL',
  [DT_RESERVATION]: 'RES',
  [DT_COMMENT]: 'CMT',
}
const DOCTYPE_MODULE: Record<string, string> = {
  [DT_PURCHASE]: 'mod_purchase',
  [DT_SALES]: 'mod_sales',
  [DT_RESERVATION]: 'mod_sales',
  [DT_CONTRACT]: 'mod_contracts',
  [DT_APPROVAL]: 'mod_approvals',
  [DT_DELEGATION]: 'mod_approvals',
}

const BUSINESS = ['mod_approvals', 'mod_purchase', 'mod_sales', 'mod_contracts']
const BASE_ACTIONS = ['read', 'create', 'write', 'submit', 'print']
interface MockUser {
  readonly position: string
  readonly core: readonly string[]
  readonly business: readonly string[]
  readonly approvalsOnly?: readonly string[]
}
const USERS: Readonly<Record<string, MockUser>> = {
  'demo@vita': {
    position: 'System Manager',
    core: ['read', 'lock_unlock'],
    business: [...BASE_ACTIONS, 'delete', 'cancel', 'approve', 'export', 'view_cost_margin', 'override_price'],
  },
  'manager@vita': { position: 'Direct Manager', core: ['read'], business: [...BASE_ACTIONS, 'cancel', 'approve', 'export'] },
  'director@vita': { position: 'Director', core: ['read'], business: [...BASE_ACTIONS, 'cancel', 'approve', 'export'] },
  'staff@vita': { position: 'Nhân viên', core: ['read'], business: BASE_ACTIONS, approvalsOnly: ['read', 'create'] },
  'viewer@vita': { position: 'Thực tập', core: ['read'], business: ['read'] },
}
const DEFAULT_USER = 'demo@vita'
const DEFAULT_LEVELS: string[][] = [
  ['manager@vita', 'demo@vita'],
  ['director@vita', 'demo@vita'],
]

const ITEMS = [
  { item_code: 'GANG-TAY', item_name: 'Găng tay y tế (hộp)', valuation_rate: '80000', actual_qty: 500 },
  { item_code: 'KHAU-TRANG', item_name: 'Khẩu trang N95 (thùng)', valuation_rate: '450000', actual_qty: 200 },
  { item_code: 'CON-70', item_name: 'Cồn 70 độ (can 5L)', valuation_rate: '120000', actual_qty: 100 },
]

// ---------------- DB ----------------

function seed(): Db {
  return { seq: {}, docs: {}, clockDays: 0 }
}

function load(): Db {
  const raw = localStorage.getItem(DB_KEY)
  return raw ? (JSON.parse(raw) as Db) : seed()
}

function save(db: Db): void {
  localStorage.setItem(DB_KEY, JSON.stringify(db))
}

function rows(db: Db, doctype: string): Doc[] {
  return (db.docs[doctype] ??= [])
}

function nowMs(db: Db): number {
  return Date.now() + db.clockDays * 86_400_000
}

function stamp(db: Db): string {
  return new Date(nowMs(db)).toISOString().replace('T', ' ').slice(0, 19)
}

function today(db: Db): string {
  return new Date(nowMs(db)).toISOString().slice(0, 10)
}

function insert(db: Db, doctype: string, data: Record<string, unknown>, user: string): Doc {
  const prefix = PREFIX[doctype] ?? 'DOC'
  const n = (db.seq[doctype] ?? 0) + 1
  db.seq[doctype] = n
  const doc: Doc = { ...data, name: `${prefix}-${String(n).padStart(4, '0')}`, owner: user, creation: stamp(db), seq: n }
  rows(db, doctype).push(doc)
  return doc
}

function find(db: Db, doctype: string, name: string): Doc {
  const d = rows(db, doctype).find((r) => r.name === name)
  if (!d) throw new ApiError(404, 'ERR_NOT_FOUND', `${doctype} ${name} not found`)
  return d
}

function comment(db: Db, refDoctype: string, refName: string, user: string, content: string): void {
  insert(db, DT_COMMENT, { reference_doctype: refDoctype, reference_name: refName, content }, user)
}

// ---------------- Session / RBAC ----------------

function currentUser(): string {
  const u = localStorage.getItem(USER_KEY)
  return u !== null && u in USERS ? u : DEFAULT_USER
}

function requestedModules(): Record<string, boolean> {
  const raw = localStorage.getItem(MODULES_KEY)
  return raw ? (JSON.parse(raw) as Record<string, boolean>) : {}
}

function effectiveModules(): Record<string, boolean> {
  const saved = requestedModules()
  const out: Record<string, boolean> = {}
  for (const m of MODULE_IDS) out[m] = m === 'mod_core' || saved[m] === true
  for (const m of ['mod_retail', 'mod_tender_moq']) out[m] = out[m] === true && out['mod_inventory'] === true
  return out
}

function permsFor(user: string, module: string): string[] {
  const u = USERS[user]
  if (!u) return []
  if (module === 'mod_core') return [...u.core]
  if (module === 'mod_approvals' && u.approvalsOnly) return [...u.approvalsOnly]
  if (BUSINESS.includes(module)) return [...u.business]
  return ['read']
}

export function mockBootstrap(): Bootstrap {
  const user = currentUser()
  const modules = effectiveModules()
  const permissions: Record<string, string[]> = {}
  for (const m of MODULE_IDS) if (modules[m] === true) permissions[m] = permsFor(user, m)
  return {
    user,
    position: USERS[user] ? [USERS[user].position] : [],
    modules,
    permissions,
    settings: { purchase_approval_threshold: PURCHASE_THRESHOLD },
  }
}

function requireModule(module: string): void {
  if (effectiveModules()[module] !== true) throw new ApiError(403, 'ERR_MODULE_DISABLED', 'ERR_MODULE_DISABLED')
}

function check(module: string, action: string): string {
  requireModule(module)
  const user = currentUser()
  if (!permsFor(user, module).includes(action)) throw new ApiError(403, 'ERR_PERMISSION_DENIED', 'ERR_PERMISSION_DENIED')
  return user
}

function fail(code: string, status: number, msg: string): never {
  throw new ApiError(status, code, msg)
}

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

// ---------------- Approvals ----------------

interface Flow {
  requester: string
  mode: 'SEQUENTIAL'
  current: number
  status: 'PENDING' | 'APPROVED' | 'REJECTED'
  levels: { approvers: string[]; quorum: number }[]
  approvals: string[][]
}
interface Audit {
  actor: string
  acted_for: string
  approve: boolean
  at: string
  via_delegation: boolean
}

function requestStatus(f: Flow): string {
  if (f.status !== 'PENDING') return f.status
  return f.current === f.levels.length - 1 ? 'PENDING_CEO_T5' : 'PENDING'
}

function approvalErr(msg: string): never {
  return fail('ERR_APPROVAL', 409, msg)
}

function createApproval(db: Db, refDoctype: string, refName: string, amount: string, requester: string, levels: string[][], slaHours: number): Doc {
  if (levels.length === 0) approvalErr('flow needs at least one level')
  const flow: Flow = {
    requester,
    mode: 'SEQUENTIAL',
    current: 0,
    status: 'PENDING',
    levels: levels.map((a) => ({ approvers: [...a].sort(), quorum: 1 })),
    approvals: levels.map(() => []),
  }
  for (const lv of flow.levels) {
    if (lv.approvers.filter((a) => a !== requester).length < lv.quorum) approvalErr('quorum unreachable: requester cannot approve')
  }
  const deadline = new Date(nowMs(db) + slaHours * 3_600_000).toISOString().replace('T', ' ').slice(0, 19)
  return insert(
    db,
    DT_APPROVAL,
    {
      ref_doctype: refDoctype,
      ref_name: refName,
      requester,
      amount,
      flow_json: JSON.stringify(flow),
      current_level: 0,
      status: requestStatus(flow),
      sla_deadline: deadline,
      audit_json: '[]',
    },
    requester,
  )
}

function activeDelegations(db: Db, delegate: string): { delegator: string }[] {
  const t = nowMs(db)
  return rows(db, DT_DELEGATION)
    .filter((d) => d['delegate'] === delegate && Date.parse(String(d['valid_from'])) <= t && t < Date.parse(String(d['valid_to'])))
    .map((d) => ({ delegator: String(d['delegator']) }))
}

function findSeat(db: Db, flow: Flow, actor: string): string | null {
  if (actor === flow.requester) return null
  const level = flow.levels[flow.current]
  if (!level) return null
  if (level.approvers.includes(actor)) return actor
  for (const d of activeDelegations(db, actor)) {
    if (level.approvers.includes(d.delegator) && !(flow.approvals[flow.current] ?? []).includes(d.delegator)) return d.delegator
  }
  return null
}

const OPEN = ['PENDING', 'PENDING_CEO_T5']

function act(name: string, approve: boolean): Record<string, unknown> {
  const actor = check('mod_approvals', 'approve')
  const db = load()
  const doc = find(db, DT_APPROVAL, name)
  if (!OPEN.includes(String(doc['status']))) approvalErr(`request already ${String(doc['status'])}`)
  const flow = JSON.parse(String(doc['flow_json'])) as Flow
  const audit = JSON.parse(String(doc['audit_json'])) as Audit[]
  if (actor === flow.requester) approvalErr('requester cannot decide own document')
  if (audit.some((a) => a.actor === actor) || flow.approvals.some((s) => s.includes(actor))) approvalErr('actor already acted on this flow (four-eyes)')
  const seat = findSeat(db, flow, actor)
  if (seat === null) approvalErr('actor is not an eligible approver or active delegate')
  const seatName = seat as string
  audit.push({ actor, acted_for: seatName, approve, at: stamp(db), via_delegation: seatName !== actor })
  if (!approve) flow.status = 'REJECTED'
  else {
    const cur = flow.approvals[flow.current] ?? []
    flow.approvals[flow.current] = [...cur, seatName]
    if (flow.current + 1 === flow.levels.length) flow.status = 'APPROVED'
    else flow.current += 1
  }
  doc['flow_json'] = JSON.stringify(flow)
  doc['current_level'] = flow.current
  doc['status'] = requestStatus(flow)
  doc['audit_json'] = JSON.stringify(audit)
  if (flow.status !== 'PENDING') {
    // Sự kiện duyệt xong -> chứng từ gốc (event bus ở backend thật)
    const ref = rows(db, String(doc['ref_doctype'])).find((r) => r.name === doc['ref_name'])
    if (ref && ref['status'] === 'Pending Approval') {
      ref['status'] = flow.status === 'APPROVED' ? 'Approved' : 'Rejected'
      comment(db, String(doc['ref_doctype']), ref.name, actor, flow.status === 'APPROVED' ? 'Đã duyệt đủ các cấp' : 'Bị từ chối')
    }
  }
  comment(db, DT_APPROVAL, name, actor, approve ? 'Đã duyệt' : 'Đã từ chối')
  save(db)
  return { name, status: doc['status'], current_level: doc['current_level'] }
}

// ---------------- Method table ----------------

type Args = Record<string, unknown>
type Handler = (a: Args) => unknown

const A = 'vita_erp.modules.approvals.api.endpoints.'
const P = 'vita_erp.modules.purchase.api.endpoints.'
const S = 'vita_erp.modules.sales.api.sales_api.'
const C = 'vita_erp.modules.contracts.api.endpoints.'

/** Hàm chưa có ở backend (chỉ mock): dùng để dựng UI trước, backend phải bổ sung. */
// MOCK_ONLY: sales_api.confirm_quotation, sales_api.cancel_quotation

function s(v: unknown): string {
  return v === undefined || v === null ? '' : String(v)
}

function transition(doc: Doc, from: readonly string[], to: string, event: string): void {
  if (!from.includes(String(doc['status']))) fail('ERR_BAD_TRANSITION', 409, `cannot ${event} from ${String(doc['status'])}`)
  doc['status'] = to
}

const HANDLERS: Record<string, Handler> = {
  // ---- approvals ----
  [`${A}my_queue`]: () => {
    const user = check('mod_approvals', 'read')
    const db = load()
    const items = rows(db, DT_APPROVAL)
      .filter((r) => {
        if (!OPEN.includes(s(r['status']))) return false
        const flow = JSON.parse(s(r['flow_json'])) as Flow
        if (flow.approvals.some((x) => x.includes(user))) return false
        return findSeat(db, flow, user) !== null
      })
      .sort((a, b) => s(a['sla_deadline']).localeCompare(s(b['sla_deadline'])))
      .map((r) => {
        const out: Record<string, unknown> = { ...r }
        delete out['flow_json']
        return out
      })
    return { items }
  },
  [`${A}approve`]: (a) => act(s(a['name']), true),
  [`${A}reject`]: (a) => act(s(a['name']), false),
  [`${A}submit_for_approval`]: (a) => {
    const user = check('mod_approvals', 'create')
    const db = load()
    const levels = (typeof a['levels'] === 'string' ? JSON.parse(a['levels']) : a['levels']) as string[][]
    const doc = createApproval(db, s(a['ref_doctype']), s(a['ref_name']), s(a['amount']), user, levels, Number(a['sla_hours'] ?? 48))
    save(db)
    return { name: doc.name }
  },
  [`${A}create_delegation`]: (a) => {
    const user = check('mod_approvals', 'create')
    const delegate = s(a['delegate'])
    const from = s(a['valid_from'])
    const to = s(a['valid_to'])
    if (Date.parse(to) <= Date.parse(from)) approvalErr('delegation window is empty')
    if (delegate === user) approvalErr('cannot delegate to self')
    const db = load()
    const doc = insert(db, DT_DELEGATION, { delegator: user, delegate, valid_from: from, valid_to: to, reason: s(a['reason']) }, user)
    save(db)
    return { name: doc.name }
  },

  // ---- purchase ----
  [`${P}create_request`]: (a) => {
    const user = check('mod_purchase', 'create')
    const lines = parseLines(a['lines_json'])
    validateAll(lines)
    const db = load()
    const total = sumLines(lines.map((l) => ({ qty: l['qty'] ?? '', unit_price: l['unit_price'] ?? '', discount: l['discount'] ?? '0' })))
    const doc = insert(db, DT_PURCHASE, { title: s(a['title']), supplier: s(a['supplier']), lines_json: JSON.stringify(lines), total, status: 'Draft' }, user)
    comment(db, DT_PURCHASE, doc.name, user, 'Tạo yêu cầu mua hàng')
    save(db)
    return { name: doc.name, total, status: 'Draft' }
  },
  [`${P}submit_request`]: (a) => {
    const user = check('mod_purchase', 'submit')
    const db = load()
    const doc = find(db, DT_PURCHASE, s(a['name']))
    transition(doc, ['Draft'], 'Pending Approval', 'submit')
    if (needsApproval(s(doc['total']), PURCHASE_THRESHOLD)) {
      if (effectiveModules()['mod_approvals'] === true) createApproval(db, DT_PURCHASE, doc.name, s(doc['total']), user, DEFAULT_LEVELS, 48)
      comment(db, DT_PURCHASE, doc.name, user, 'Gửi duyệt (tổng đạt ngưỡng)')
    } else {
      doc['status'] = 'Approved'
      comment(db, DT_PURCHASE, doc.name, user, 'Tự duyệt (dưới ngưỡng)')
    }
    save(db)
    return { name: doc.name, status: doc['status'] }
  },
  [`${P}reopen_request`]: (a) => {
    const user = check('mod_purchase', 'write')
    const db = load()
    const doc = find(db, DT_PURCHASE, s(a['name']))
    transition(doc, ['Rejected'], 'Draft', 'reopen')
    comment(db, DT_PURCHASE, doc.name, user, 'Mở lại để chỉnh sửa')
    save(db)
    return { name: doc.name, status: doc['status'] }
  },

  // ---- sales ----
  [`${S}simulate_quotation`]: (a) => {
    check('mod_sales', 'read')
    const lines = parseLines(a['lines'])
    validateAll(lines)
    const t = quotationTotals(lines.map(toMoneyLine), Number(a['tax_inclusive'] ?? 0) === 1)
    return { ...t, simulated: true }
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
    const doc = insert(db, DT_SALES, { customer: s(a['customer']), tax_inclusive: inclusive ? 1 : 0, lines_json: JSON.stringify(lines), total: t.total, status: 'Draft' }, user)
    comment(db, DT_SALES, doc.name, user, 'Tạo báo giá')
    save(db)
    return { name: doc.name, status: 'Draft', total: t.total }
  },
  [`${S}update_quotation`]: (a) => {
    const user = check('mod_sales', 'write')
    const db = load()
    const doc = find(db, DT_SALES, s(a['name']))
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
    const doc = find(db, DT_SALES, s(a['name']))
    transition(doc, ['Draft'], 'Pending Approval', 'submit')
    if (effectiveModules()['mod_approvals'] === true) createApproval(db, DT_SALES, doc.name, s(doc['total']), user, DEFAULT_LEVELS, 48)
    comment(db, DT_SALES, doc.name, user, 'Gửi duyệt báo giá')
    save(db)
    return { name: doc.name, status: doc['status'], reason: 'approval requested' }
  },
  [`${S}confirm_quotation`]: (a) => {
    const user = check('mod_sales', 'submit')
    const db = load()
    const doc = find(db, DT_SALES, s(a['name']))
    transition(doc, ['Approved'], 'Confirmed', 'confirm')
    const need = new Map<string, number>()
    for (const l of parseLines(doc['lines_json'])) need.set(s(l['item']), (need.get(s(l['item'])) ?? 0) + Number(l['qty']))
    for (const [item, qty] of need) {
      if (available(db, item) < qty) fail('ERR_INSUFFICIENT_STOCK', 409, `không đủ tồn khả dụng cho ${item}`)
    }
    for (const [item, qty] of need) {
      insert(db, DT_RESERVATION, { item, warehouse: WAREHOUSE, qty, reserved_for: doc.name, status: 'RESERVED' }, user)
    }
    comment(db, DT_SALES, doc.name, user, 'Xác nhận đơn bán, giữ chỗ tồn kho')
    save(db)
    return { name: doc.name, status: 'Confirmed' }
  },
  [`${S}cancel_quotation`]: (a) => {
    const user = check('mod_sales', 'cancel')
    const db = load()
    const doc = find(db, DT_SALES, s(a['name']))
    transition(doc, ['Draft', 'Pending Approval', 'Approved', 'Confirmed'], 'Cancelled', 'cancel')
    let released = 0
    for (const r of rows(db, DT_RESERVATION)) {
      if (r['reserved_for'] === doc.name && r['status'] === 'RESERVED') {
        r['status'] = 'RELEASED'
        released += 1
      }
    }
    for (const r of rows(db, DT_APPROVAL)) {
      if (r['ref_name'] === doc.name && OPEN.includes(s(r['status']))) r['status'] = 'REJECTED'
    }
    comment(db, DT_SALES, doc.name, user, `Huỷ; giải phóng ${released} giữ chỗ tồn kho`)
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
    const doc = insert(db, DT_CONTRACT, { title: s(a['title']), party: s(a['party']), value, start_date: start, end_date: end === '' ? null : end, status: 'Draft' }, user)
    comment(db, DT_CONTRACT, doc.name, user, 'Tạo hợp đồng')
    save(db)
    return { name: doc.name, status: 'Draft' }
  },
  [`${C}activate_contract`]: (a) => {
    const user = check('mod_contracts', 'write')
    const db = load()
    const doc = find(db, DT_CONTRACT, s(a['name']))
    const end = s(doc['end_date'])
    if (end !== '' && end < today(db)) fail('ERR_INVALID_CONTRACT', 400, 'cannot activate an already expired contract')
    transition(doc, ['Draft'], 'Active', 'activate')
    comment(db, DT_CONTRACT, doc.name, user, 'Kích hoạt hợp đồng')
    save(db)
    return { name: doc.name, status: 'Active' }
  },
  [`${C}terminate_contract`]: (a) => {
    const user = check('mod_contracts', 'write')
    const db = load()
    const doc = find(db, DT_CONTRACT, s(a['name']))
    transition(doc, ['Active'], 'Terminated', 'terminate')
    comment(db, DT_CONTRACT, doc.name, user, 'Chấm dứt hợp đồng')
    save(db)
    return { name: doc.name, status: 'Terminated' }
  },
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

function reservedQty(db: Db, item: string): number {
  return rows(db, DT_RESERVATION)
    .filter((r) => r['item'] === item && r['status'] === 'RESERVED')
    .reduce((sum, r) => sum + Number(r['qty']), 0)
}

function available(db: Db, item: string): number {
  const base = ITEMS.find((i) => i.item_code === item)?.actual_qty ?? 0
  return base - reservedQty(db, item)
}

export function mockMethod(path: string, args: Args): unknown {
  const h = HANDLERS[path]
  if (!h) throw new ApiError(404, 'ERR_NOT_FOUND', `method ${path} not found`)
  return h(args)
}

// ---------------- REST (/api/resource) ----------------

function visibleTo(doctype: string): void {
  const m = DOCTYPE_MODULE[doctype]
  if (m === undefined) return
  requireModule(m)
  if (!permsFor(currentUser(), m).includes('read')) throw new ApiError(403, 'ERR_PERMISSION_DENIED', 'ERR_PERMISSION_DENIED')
}

export function mockList(doctype: string, filters: Readonly<Record<string, string>>): unknown[] {
  const m = DOCTYPE_MODULE[doctype]
  if (m !== undefined && effectiveModules()[m] !== true) return [] // permission_query_conditions: "1=0"
  visibleTo(doctype)
  const db = load()
  if (doctype === 'Item') return ITEMS.map(({ item_code, item_name }) => ({ name: item_code, item_code, item_name }))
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
  return find(load(), doctype, name)
}

// ---------------- Dev/E2E hooks ----------------

function runScheduler(): number {
  const db = load()
  let n = 0
  for (const c of rows(db, DT_CONTRACT)) {
    const end = s(c['end_date'])
    if (c['status'] === 'Active' && end !== '' && end < today(db)) {
      c['status'] = 'Expired'
      comment(db, DT_CONTRACT, c.name, 'Administrator', 'Scheduler: hợp đồng quá hạn -> Expired')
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
