/** Mock mod_inventory: giữ chỗ FEFO, giải phóng, và danh mục Lô (Batch) với CO/CQ. */
import { check, DT, dayOffset, fail, insert, load, rows, s, save, stamp, WAREHOUSE, type Args, type Db, type Handler } from './db'

interface LotSeed {
  readonly name: string
  readonly item: string
  readonly mfg: number
  readonly exp: number
  readonly qty: number
  readonly co: string
  readonly cq: string
  readonly reg: string
}

/** Tổng batch_qty của từng mặt hàng bằng tồn thực (Bin) ở ITEMS. */
const LOTS: readonly LotSeed[] = [
  { name: 'LOT-GT-01', item: 'GANG-TAY', mfg: -100, exp: 400, qty: 300, co: 'VERIFIED', cq: 'VERIFIED', reg: 'VN-GT-001' },
  { name: 'LOT-GT-02', item: 'GANG-TAY', mfg: -300, exp: 60, qty: 150, co: 'VERIFIED', cq: 'PENDING', reg: 'VN-GT-002' },
  { name: 'LOT-GT-03', item: 'GANG-TAY', mfg: -400, exp: -5, qty: 50, co: 'VERIFIED', cq: 'VERIFIED', reg: 'VN-GT-003' },
  { name: 'LOT-KT-01', item: 'KHAU-TRANG', mfg: -50, exp: 200, qty: 200, co: 'VERIFIED', cq: 'VERIFIED', reg: 'VN-KT-001' },
  { name: 'LOT-CO-01', item: 'CON-70', mfg: -60, exp: 25, qty: 100, co: 'VERIFIED', cq: 'VERIFIED', reg: '' },
]

export interface MockLot {
  readonly name: string
  readonly item: string
  readonly manufacturing_date: string
  readonly expiry_date: string
  readonly batch_qty: number
  readonly custom_co_status: string
  readonly custom_cq_status: string
  readonly custom_registration_number: string
  readonly custom_compliance_ready: number
}

/** Mirror shelf_life_fefo.compliance_ready: CO, CQ VERIFIED và có số đăng ký. */
function complianceReady(l: LotSeed): boolean {
  return l.co === 'VERIFIED' && l.cq === 'VERIFIED' && l.reg.trim() !== ''
}

export function batches(db: Db): MockLot[] {
  return LOTS.map((l) => ({
    name: l.name,
    item: l.item,
    manufacturing_date: dayOffset(db, l.mfg),
    expiry_date: dayOffset(db, l.exp),
    batch_qty: l.qty,
    custom_co_status: l.co,
    custom_cq_status: l.cq,
    custom_registration_number: l.reg,
    custom_compliance_ready: complianceReady(l) ? 1 : 0,
  }))
}

export function reservedQty(db: Db, item: string): number {
  return rows(db, DT.reservation)
    .filter((r) => r['item'] === item && r['status'] === 'RESERVED')
    .reduce((sum, r) => sum + Number(r['qty']), 0)
}

function reservedByLot(db: Db, item: string): Map<string, number> {
  const m = new Map<string, number>()
  for (const r of rows(db, DT.reservation)) {
    if (r['item'] === item && r['status'] === 'RESERVED' && typeof r['lot_id'] === 'string') {
      m.set(r['lot_id'], (m.get(r['lot_id']) ?? 0) + Number(r['qty']))
    }
  }
  return m
}

interface Alloc {
  readonly lot: MockLot
  readonly qty: number
}

/** FEFO thuần: hết hạn sớm trước (hoà theo mã lô), không vượt tồn lô còn trống; `eligible` lọc lô đạt chuẩn. */
export function allocateFefo(db: Db, item: string, qty: number, eligible: (l: MockLot) => boolean): { allocations: Alloc[]; shortage: number } {
  const held = reservedByLot(db, item)
  let remaining = qty
  const out: Alloc[] = []
  const lots = batches(db)
    .filter((l) => l.item === item)
    .sort((a, b) => (a.expiry_date === b.expiry_date ? a.name.localeCompare(b.name) : a.expiry_date.localeCompare(b.expiry_date)))
  for (const l of lots) {
    if (remaining <= 0) break
    const free = l.batch_qty - (held.get(l.name) ?? 0)
    if (!eligible(l) || free <= 0) continue
    const take = Math.min(remaining, free)
    out.push({ lot: l, qty: take })
    remaining -= take
  }
  return { allocations: out, shortage: remaining }
}

function notExpired(db: Db): (l: MockLot) => boolean {
  const t = dayOffset(db, 0)
  return (l) => l.expiry_date > t
}

function positive(raw: unknown): number {
  const n = Number(s(raw))
  if (!Number.isFinite(n) || n <= 0) fail('ERR_BAD_ARGUMENT', 400, 'qty must be > 0')
  return n
}

function shape(res: { allocations: Alloc[]; shortage: number }): Record<string, unknown> {
  return {
    allocations: res.allocations.map((a) => ({ lot_id: a.lot.name, qty: String(a.qty) })),
    shortage: String(res.shortage),
    full: res.shortage === 0,
  }
}

const R = 'vita_erp.modules.inventory.api.reservation.'

export function inventoryHandlers(): Record<string, Handler> {
  return {
    [`${R}simulate_reserve`]: (a: Args) => {
      check('mod_inventory', 'read')
      const db = load()
      return shape(allocateFefo(db, s(a['item']), positive(a['qty']), notExpired(db)))
    },
    [`${R}reserve`]: (a: Args) => {
      const user = check('mod_inventory', 'write')
      const db = load()
      const res = allocateFefo(db, s(a['item']), positive(a['qty']), notExpired(db))
      for (const al of res.allocations) {
        insert(
          db,
          DT.reservation,
          { item: s(a['item']), warehouse: s(a['warehouse']) || WAREHOUSE, qty: al.qty, lot_id: al.lot.name, expiry_date: al.lot.expiry_date, reserved_for: s(a['reserved_for']), status: 'RESERVED' },
          user,
        )
      }
      save(db)
      return shape(res)
    },
    [`${R}release`]: (a: Args) => {
      check('mod_inventory', 'write')
      const db = load()
      let released = 0
      for (const r of rows(db, DT.reservation)) {
        if (r['reserved_for'] === s(a['reserved_for']) && r['status'] === 'RESERVED') {
          Object.assign(r, { status: 'RELEASED', released_at: stamp(db), release_reason: s(a['reason']) || 'MANUAL' })
          released += 1
        }
      }
      save(db)
      return { released }
    },
  }
}
