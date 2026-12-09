/**
 * Nền chung của server giả (VITE_MOCK=1): CSDL localStorage, RBAC theo vị trí, bật/tắt module.
 * Quy tắc phải khớp backend thật (vita_core.registry, rbac, doctype_map).
 */
import { MODULE_IDS, type Bootstrap } from '../access'
import { ApiError } from '../apiError'
import { fixtures } from './fixtures'
import { DB_KEY, MODULES_KEY, USER_KEY } from './keys'

export type Doc = Record<string, unknown> & { name: string }
export interface Db {
  seq: Record<string, number>
  docs: Record<string, Doc[]>
  clockDays: number
}
export type Args = Record<string, unknown>
export type Handler = (a: Args) => unknown

export const DT = {
  purchase: 'Vita Purchase Request',
  sales: 'Vita Sales Quotation',
  contract: 'Vita Contract',
  approval: 'Vita Approval Request',
  delegation: 'Vita Approval Delegation',
  reservation: 'Vita Stock Reservation',
  invoice: 'Vita Invoice Draft',
  priceRule: 'Vita Price Rule',
  promotion: 'Vita Promotion',
  leave: 'Vita Leave Request',
  balance: 'Vita Leave Balance',
  checkin: 'Vita Checkin',
  geofence: 'Vita Geofence',
  tender: 'Vita Tender',
  callOff: 'Vita Tender Call Off',
  pool: 'Vita Purchase Pool',
  comment: 'Comment',
} as const

export const PURCHASE_THRESHOLD = '5000000'
export const WAREHOUSE = 'Kho chính'
export const DEFAULT_LEVELS: string[][] = [
  ['manager@vita', 'demo@vita'],
  ['director@vita', 'demo@vita'],
]

const PREFIX: Record<string, string> = {
  [DT.purchase]: 'PR',
  [DT.sales]: 'SQ',
  [DT.contract]: 'CT',
  [DT.approval]: 'AR',
  [DT.delegation]: 'DEL',
  [DT.reservation]: 'RES',
  [DT.invoice]: 'INV',
  [DT.priceRule]: 'PRULE',
  [DT.promotion]: 'PROMO',
  [DT.leave]: 'LR',
  [DT.balance]: 'LB',
  [DT.checkin]: 'CK',
  [DT.geofence]: 'GEO',
  [DT.tender]: 'TND',
  [DT.callOff]: 'TCO',
  [DT.pool]: 'POOL',
  [DT.comment]: 'CMT',
}

/** Bản sao doctype_map.py của backend: DocType -> module. */
const DOCTYPE_MODULE: Record<string, string> = {
  [DT.approval]: 'mod_approvals',
  [DT.delegation]: 'mod_approvals',
  [DT.purchase]: 'mod_purchase',
  [DT.sales]: 'mod_sales',
  [DT.contract]: 'mod_contracts',
  [DT.reservation]: 'mod_inventory',
  [DT.invoice]: 'mod_accounting',
  [DT.priceRule]: 'mod_retail',
  [DT.promotion]: 'mod_retail',
  [DT.leave]: 'mod_hrm',
  [DT.balance]: 'mod_hrm',
  [DT.checkin]: 'mod_hrm',
  [DT.geofence]: 'mod_hrm',
  [DT.tender]: 'mod_tender_moq',
  [DT.callOff]: 'mod_tender_moq',
  [DT.pool]: 'mod_tender_moq',
}

const BUSINESS = [
  'mod_approvals',
  'mod_purchase',
  'mod_sales',
  'mod_contracts',
  'mod_inventory',
  'mod_accounting',
  'mod_retail',
  'mod_hrm',
  'mod_tender_moq',
]
const BASE_ACTIONS = ['read', 'create', 'write', 'submit', 'print']
interface MockUser {
  readonly position: string
  readonly core: readonly string[]
  readonly business: readonly string[]
  readonly approvalsOnly?: readonly string[]
}
export const USERS: Readonly<Record<string, MockUser>> = {
  'demo@vita': {
    position: 'System Manager',
    core: ['read', 'lock_unlock'],
    business: [...BASE_ACTIONS, 'delete', 'cancel', 'approve', 'export', 'view_cost_margin', 'override_price', 'lock_unlock'],
  },
  'manager@vita': { position: 'Direct Manager', core: ['read'], business: [...BASE_ACTIONS, 'cancel', 'approve', 'export'] },
  'director@vita': { position: 'Director', core: ['read'], business: [...BASE_ACTIONS, 'cancel', 'approve', 'export'] },
  'staff@vita': { position: 'Nhân viên', core: ['read'], business: BASE_ACTIONS, approvalsOnly: ['read', 'create'] },
  'viewer@vita': { position: 'Thực tập', core: ['read'], business: ['read'] },
}
const DEFAULT_USER = 'demo@vita'

export const ITEMS = [
  { item_code: 'GANG-TAY', item_name: 'Găng tay y tế (hộp)', valuation_rate: '80000', actual_qty: 500 },
  { item_code: 'KHAU-TRANG', item_name: 'Khẩu trang N95 (thùng)', valuation_rate: '450000', actual_qty: 200 },
  { item_code: 'CON-70', item_name: 'Cồn 70 độ (can 5L)', valuation_rate: '120000', actual_qty: 100 },
]

// ---------------- DB ----------------

function seed(): Db {
  const db: Db = { seq: {}, docs: {}, clockDays: 0 }
  for (const f of fixtures((n) => isoDay(Date.now() + n * 86_400_000))) insert(db, f.doctype, f.data, 'Administrator')
  return db
}

function isoDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10)
}

export function load(): Db {
  const raw = localStorage.getItem(DB_KEY)
  return raw ? (JSON.parse(raw) as Db) : seed()
}

export function save(db: Db): void {
  localStorage.setItem(DB_KEY, JSON.stringify(db))
}

export function rows(db: Db, doctype: string): Doc[] {
  return (db.docs[doctype] ??= [])
}

export function nowMs(db: Db): number {
  return Date.now() + db.clockDays * 86_400_000
}

export function stamp(db: Db): string {
  return new Date(nowMs(db)).toISOString().replace('T', ' ').slice(0, 19)
}

export function today(db: Db): string {
  return isoDay(nowMs(db))
}

/** Ngày `n` ngày sau hôm nay theo đồng hồ mock. */
export function dayOffset(db: Db, n: number): string {
  return isoDay(nowMs(db) + n * 86_400_000)
}

export function insert(db: Db, doctype: string, data: Record<string, unknown>, user: string): Doc {
  const prefix = PREFIX[doctype] ?? 'DOC'
  const n = (db.seq[doctype] ?? 0) + 1
  db.seq[doctype] = n
  const doc: Doc = { ...data, name: `${prefix}-${String(n).padStart(4, '0')}`, owner: user, creation: stamp(db), seq: n }
  rows(db, doctype).push(doc)
  return doc
}

export function find(db: Db, doctype: string, name: string): Doc {
  const d = rows(db, doctype).find((r) => r.name === name)
  if (!d) throw new ApiError(404, 'ERR_NOT_FOUND', `${doctype} ${name} not found`)
  return d
}

export function comment(db: Db, refDoctype: string, refName: string, user: string, content: string): void {
  insert(db, DT.comment, { reference_doctype: refDoctype, reference_name: refName, content }, user)
}

export function s(v: unknown): string {
  return v === undefined || v === null ? '' : String(v)
}

export function fail(code: string, status: number, msg: string): never {
  throw new ApiError(status, code, msg)
}

// ---------------- Session / RBAC ----------------

export function currentUser(): string {
  const u = localStorage.getItem(USER_KEY)
  return u !== null && u in USERS ? u : DEFAULT_USER
}

function requestedModules(): Record<string, boolean> {
  const raw = localStorage.getItem(MODULES_KEY)
  return raw ? (JSON.parse(raw) as Record<string, boolean>) : {}
}

const PARITY_DEPS: Readonly<Record<string, readonly string[]>> = {
  mod_treasury: ['mod_accounting'],
  mod_einvoice: ['mod_accounting'],
  mod_accounting_reports: ['mod_accounting'],
  mod_inventory_ops: ['mod_inventory'],
  mod_tender_kanban: ['mod_tender_moq'],
  mod_hrm_comp: ['mod_hrm'],
}

export function effectiveModules(): Record<string, boolean> {
  const saved = requestedModules()
  const out: Record<string, boolean> = {}
  for (const m of MODULE_IDS) out[m] = m === 'mod_core' || saved[m] === true
  for (const m of ['mod_retail', 'mod_tender_moq']) out[m] = out[m] === true && out['mod_inventory'] === true
  // 12 module parity: bật hiệu lực chỉ khi phụ thuộc lõi bật (khớp parity_registry.PARITY_HARD_DEPS)
  for (const [m, deps] of Object.entries(PARITY_DEPS)) out[m] = out[m] === true && deps.every((d) => out[d] === true)
  return out
}

export function permsFor(user: string, module: string): string[] {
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
    canary: { percent: 100, in_canary: true },
    settings: { purchase_approval_threshold: PURCHASE_THRESHOLD },
  }
}

export function requireModule(module: string): void {
  if (effectiveModules()[module] !== true) throw new ApiError(403, 'ERR_MODULE_DISABLED', 'ERR_MODULE_DISABLED')
}

/** Mô phỏng module_guard + check(module, action) của backend. Trả người dùng hiện tại. */
export function check(module: string, action: string): string {
  requireModule(module)
  const user = currentUser()
  if (!permsFor(user, module).includes(action)) throw new ApiError(403, 'ERR_PERMISSION_DENIED', 'ERR_PERMISSION_DENIED')
  return user
}

export function moduleOfDoctype(doctype: string): string | undefined {
  return DOCTYPE_MODULE[doctype]
}

export function setModuleFlag(module: string, enabled: boolean): void {
  localStorage.setItem(MODULES_KEY, JSON.stringify({ ...requestedModules(), [module]: enabled }))
}
