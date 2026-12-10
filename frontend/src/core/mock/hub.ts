/**
 * Mock 5 màn Thầu/MOQ (G072): tháp điều khiển, hợp đồng, đơn gọi hàng, bổ sung hàng, gom MOQ.
 * Dữ liệu suy ra từ DB giả (gói thầu, đơn gọi, rổ, dòng rổ). Không có AI trong mock (ai.module_on = false).
 * Số liệu đầy đủ do backend thật tính và được kiểm bằng live-g072.spec.ts; mock chỉ giữ hình dạng payload và quyền.
 */
import { allocateFefo } from './inventory'
import { check, DT, fail, find, insert, load, rows, s, save, stamp, today, WAREHOUSE, type Args, type Db, type Doc, type Handler } from './db'
import { dec, linesOf, pct, reasonsOf, str, totals } from './tower'

const CTL = 'vita_erp.modules.tender_moq.api.control.'
const REP = 'vita_erp.modules.tender_moq.api.replenish.'
const HUB = 'vita_erp.modules.tender_moq.api.hub.'
const MODULE = 'mod_tender_moq'
const AI_OFF = { module_on: false, available: false, reason: 'Module AI Copilot đang tắt' }
const ITEM = 'GANG-TAY'
const ITEM_NAME = 'Găng tay y tế (hộp)'

const can = (a: string): boolean => {
  try {
    check(MODULE, a)
    return true
  } catch {
    return false
  }
}

function quotaOf(t: Doc): Record<string, string> {
  const eff = dec(t['won_qty'], 'won') + dec(t['amended_delta'], 'delta')
  const max = (eff * (100000n + dec(t['tolerance_percent'], 'tol'))) / 100000n
  const called = dec(t['called_qty'], 'called')
  return { effective: str(eff), max_allowed: str(max), remaining_base: str(eff - called), remaining_max: str(max - called), usage_pct: pct(called, eff), tolerance_used: str(called > eff ? called - eff : 0n) }
}

function contractHead(t: Doc): Record<string, unknown> {
  const q = quotaOf(t)
  const usage = Number(q['usage_pct'])
  return {
    name: t.name,
    tender_name: s(t['tender_name']),
    hospital: s(t['customer']),
    contract_no: `HĐ-${t.name}`,
    bid_decision_no: '',
    tender_type: 'OPEN',
    status: s(t['status']),
    start_date: null,
    end_date: null,
    days_left: null,
    contract_value: '0',
    won_qty: str(dec(t['won_qty'], 'won')),
    amended_delta: str(dec(t['amended_delta'], 'delta')),
    tolerance_percent: str(dec(t['tolerance_percent'], 'tol')),
    called_qty: str(dec(t['called_qty'], 'called')),
    quota: q,
    tone: usage >= 100 ? 'danger' : usage >= 80 ? 'warning' : 'success',
    min_shelf_life_months: '6',
    min_shelf_life_ratio: '0.4',
    require_full_compliance: true,
    delivery_sla_days: 7,
    standard_label: 'Còn từ 6 tháng, từ 40% vòng đời',
    sla_label: 'Giao trong 7 ngày',
    expiring_soon: false,
  }
}

const callOffsOf = (db: Db, tender?: string): Doc[] => rows(db, DT.callOff).filter((c) => tender === undefined || c['tender'] === tender)

function gridFor(db: Db, co: Doc): { grid: Record<string, unknown>[]; shortage: number } {
  const need = Number(co['qty'])
  const res = allocateFefo(db, ITEM, need, () => true)
  const got = need - res.shortage
  return {
    shortage: res.shortage,
    grid: [
      {
        line: `${co.name}-1`,
        item: ITEM,
        item_name: ITEM_NAME,
        need: String(need),
        physical: String(got),
        eligible: String(got),
        excluded: '0',
        allocatable: String(got),
        shortage: String(res.shortage),
        branch: res.shortage > 0 ? 'RED' : 'GREEN',
        lead_light: res.shortage > 0 ? 'RED' : 'GREEN',
        slack_sea: res.shortage > 0 ? -3 : 20,
        slack_air: 10,
        latest_po_sea: today(db),
        mode: res.shortage > 0 ? 'AIR' : 'SEA',
        default_lead_time: false,
        tolerance_warning: false,
      },
    ],
  }
}

function callOffRow(db: Db, co: Doc): Record<string, unknown> {
  const g = gridFor(db, co)
  return { name: co.name, hospital_doc_ref: '', qty: s(co['qty']), delivery_date: s(co['delivery_date']), status: s(co['status']), allocation_status: s(co['allocation_status']) || 'RECEIVED', sla_risk_level: g.shortage > 0 ? 'RED' : 'GREEN', shortage: String(g.shortage) }
}

function contractDetail(a: Args): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const t = find(db, DT.tender, s(a['tender']))
  return {
    ...contractHead(t),
    items: [{ name: `${t.name}-1`, item: ITEM, item_name: ITEM_NAME, category: 'Vật tư tiêu hao', won_qty: str(dec(t['won_qty'], 'won')), called_qty: str(dec(t['called_qty'], 'called')), remaining: quotaOf(t)['remaining_base'], unit_price: '0', value: '0', physical: '0', eligible: '0', eligible_short: false }],
    call_offs: callOffsOf(db, t.name).map((c) => callOffRow(db, c)),
    annexes: [],
    documents: [],
    deliveries: [],
    debt: { delivered_qty: '0', billed: '0', paid: '0', outstanding: '0', overdue: '0' },
    ai: AI_OFF,
    caps: { write: can('write'), create: can('create') },
  }
}

function callOffDetail(a: Args): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const co = find(db, DT.callOff, s(a['call_off']))
  const t = find(db, DT.tender, s(co['tender']))
  const g = gridFor(db, co)
  const done = ['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED'].includes(s(co['allocation_status']))
  return {
    name: co.name,
    tender: t.name,
    tender_name: s(t['tender_name']),
    hospital: s(t['customer']),
    contract_no: `HĐ-${t.name}`,
    status: s(co['status']),
    allocation_status: s(co['allocation_status']) || 'RECEIVED',
    delivery_date: s(co['delivery_date']),
    received_on: null,
    hospital_doc_ref: '',
    dispatch_text: '',
    qty: s(co['qty']),
    standard_label: 'Còn từ 6 tháng, từ 40% vòng đời',
    requirement: { min_months: '6', min_ratio: '0.4', require_full_compliance: true },
    grid: g.grid,
    worst: g.shortage > 0 ? 'RED' : 'GREEN',
    totals: { need: s(co['qty']), allocatable: String(Number(co['qty']) - g.shortage), shortage: String(g.shortage) },
    demands: [],
    ai: AI_OFF,
    caps: { confirm: can('write') && s(co['status']) === 'Open' && !done, edit_lines: can('write') && s(co['status']) === 'Open' && !done, cancel: can('cancel') && s(co['status']) === 'Open' },
  }
}

function confirmAllocation(a: Args): Record<string, unknown> {
  const user = check(MODULE, 'write')
  const db = load()
  const co = find(db, DT.callOff, s(a['call_off']))
  if (['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED'].includes(s(co['allocation_status']))) fail('ERR_INVALID_INPUT', 409, 'call-off already allocated')
  const need = Number(co['qty'])
  const res = allocateFefo(db, ITEM, need, () => true)
  for (const al of res.allocations) insert(db, DT.reservation, { item: ITEM, warehouse: WAREHOUSE, qty: al.qty, lot_id: al.lot.name, expiry_date: al.lot.expiry_date, reserved_for: String(co.name), status: 'RESERVED' }, user)
  co['allocation_status'] = res.shortage > 0 ? 'PARTIALLY_ALLOCATED' : 'FULLY_ALLOCATED'
  save(db)
  return { simulated: false, name: co.name, allocation_status: s(co['allocation_status']), reserved: String(need - res.shortage), shortage: String(res.shortage), demands: [] }
}

// ---------------- Pool ----------------

function poolCard(p: Doc): Record<string, unknown> {
  const lines = linesOf(p.name)
  const t = totals(lines)
  const moq = dec(p['moq_qty'], 'moq')
  const mov = dec(p['mov_amount'], 'mov')
  const moqOk = t.qty >= moq && t.value >= mov
  const locked = p['locked'] === 1
  const status = locked ? 'LOCKED' : moqOk ? 'MOQ_MET' : p['pool_type'] === 'CO_PURCHASE' ? 'OPEN_COPURCHASE' : 'OPEN_INTERNAL'
  const pending = lines.filter((l) => l['participant_type'] === 'EXTERNAL_PARTNER' && !['CONFIRMED', 'DEPOSITED'].includes(s(l['commitment_status'])))
  const missing = moq > t.qty ? moq - t.qty : 0n
  return {
    name: p.name,
    title: s(p['title']) || `Rổ ${p.name}`,
    pool_type: s(p['pool_type']),
    supplier: 'Nhà cung cấp mock',
    item: ITEM,
    item_name: ITEM_NAME,
    status,
    shipping_mode: 'SEA',
    importer: s(p['importer_entity_name']),
    deadline: null,
    hours_left: null,
    urgent: false,
    moq_qty: str(moq),
    mov_amount: str(mov),
    qty: str(t.qty),
    value: str(t.value),
    moq_pct: pct(t.qty, moq),
    mov_pct: pct(t.value, mov),
    moq_ok: moqOk,
    segments: [
      { key: 'INTERNAL_REQUIRED', qty: str(t.qty), pct: pct(t.qty, moq) },
      { key: 'INTERNAL_PLANNED', qty: '0', pct: '0' },
      { key: 'PARTNER', qty: '0', pct: '0' },
      { key: 'SHORTFALL', qty: str(missing), pct: pct(missing, moq) },
    ],
    partners_confirmed: lines.filter((l) => l['participant_type'] === 'EXTERNAL_PARTNER').length - pending.length,
    partners_pending: pending.length,
    pending_qty: str(pending.reduce((x, l) => x + dec(l['qty'], 'qty'), 0n)),
    po_reference: s(p['po_reference']),
    locked,
  }
}

function poolBoard(): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const cards = rows(db, DT.pool).map((p) => poolCard(p))
  return { server_now: stamp(db), pools: cards, caps: { create: can('create') }, counts: { urgent: 0, moq_met: cards.filter((c) => c['status'] === 'MOQ_MET').length, open: cards.filter((c) => String(c['status']).startsWith('OPEN')).length } }
}

function poolDetail(a: Args): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const p = find(db, DT.pool, s(a['pool']))
  const card = poolCard(p)
  const lines = linesOf(p.name)
  const why = reasonsOf(p, lines)
  return {
    ...card,
    server_now: stamp(db),
    loa_holder_ref: '',
    document_handover_policy: '',
    monthly_demand_qty: '0',
    shelf_life_months: '0',
    unit_fob_price: '0',
    exception_approved: p['exception_approved'] === 1,
    exception_requested: false,
    can_lock: why.length === 0 && p['locked'] !== 1,
    lock_reasons: why,
    lines: lines.map((l) => ({
      name: l.name,
      participant: s(l['participant']),
      participant_type: s(l['participant_type']),
      customer: '',
      commitment_status: s(l['commitment_status']),
      item: s(l['item']),
      qty: s(l['qty']),
      fob_value: s(l['fob_value']),
      weight_kg: s(l['weight_kg']),
      volume_cbm: s(l['volume_cbm']),
      shared_cost: '0',
      unit_landed_cost: '0',
      handover_value: '0',
      counted: true,
      confirmed_by: '',
      confirmed_on: null,
    })),
    ledger: [],
    decision: null,
    decision_note: 'Chưa có dữ liệu tiêu thụ để tính chỉ số rủi ro cận date',
    committed_value: str(totals(lines).value),
    demands: [],
    caps: { write: can('write'), lock: can('lock_unlock'), approve: can('approve') },
  }
}

function lockAndCreatePo(a: Args): Record<string, unknown> {
  check(MODULE, 'lock_unlock')
  const db = load()
  const p = find(db, DT.pool, s(a['pool']))
  if (p['locked'] === 1) return { name: p.name, po: s(p['po_reference']), locked: true, existing: true }
  const why = reasonsOf(p, linesOf(p.name))
  if (why.length > 0) fail('ERR_POOL_STATE', 409, why.join(','))
  const po = `PO-MOCK-${p.name}`
  p['locked'] = 1
  p['po_reference'] = po
  save(db)
  return { name: p.name, po, locked: true }
}

// ---------------- Dashboard, hợp đồng, bổ sung ----------------

function overview(): Record<string, unknown> {
  check(MODULE, 'read')
  const db = load()
  const tenders = rows(db, DT.tender)
  const open = callOffsOf(db).filter((c) => s(c['status']) === 'Open')
  const queue = open
    .filter((c) => !['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED'].includes(s(c['allocation_status'])))
    .map((c) => ({
      key: `CO:${c.name}`,
      kind: 'CALL_OFF_PENDING',
      severity: 'high',
      severity_label: 'Cao',
      due_in_days: 3,
      title: `Đơn gọi ${c.name} chờ giữ chỗ`,
      detail: `${s(c['qty'])} ${ITEM_NAME}`,
      route: `/vita/tender/call-offs/${c.name}`,
      action: { key: 'CONFIRM_ALLOCATION', method: 'confirm_allocation', params: { call_off: c.name }, allowed: can('write'), reason: can('write') ? '' : 'Cần quyền ghi để giữ chỗ' },
    }))
  return {
    server_today: today(db),
    kpi: {
      contract: { count: tenders.length, total_value: '0', called_value: '0', called_pct: '0' },
      call_offs: { flagged: queue.length, red: 0, shortage: 0, open: open.length },
      pools: { urgent: 0, open: rows(db, DT.pool).filter((p) => p['locked'] !== 1).length, hours_min: null },
      lots: { soon: 0, below: 0, horizon_days: 60 },
    },
    queue,
    lots: [],
    ai: AI_OFF,
  }
}

export function hubHandlers(): Record<string, Handler> {
  return {
    [`${CTL}overview`]: overview,
    [`${CTL}contract_list`]: () => {
      check(MODULE, 'read')
      const db = load()
      return {
        rows: rows(db, DT.tender).map((t) => ({ ...contractHead(t), open_call_offs: callOffsOf(db, t.name).filter((c) => s(c['status']) === 'Open').length, red_call_offs: 0 })),
        caps: { create: can('create') },
      }
    },
    [`${CTL}contract_detail`]: contractDetail,
    [`${CTL}call_off_detail`]: callOffDetail,
    [`${CTL}simulate_allocation`]: (a) => {
      check(MODULE, 'read')
      const db = load()
      const co = find(db, DT.callOff, s(a['call_off']))
      return { simulated: true, allocation_status: gridFor(db, co).shortage > 0 ? 'PARTIALLY_ALLOCATED' : 'FULLY_ALLOCATED', grid: gridFor(db, co).grid }
    },
    [`${CTL}confirm_allocation`]: confirmAllocation,
    [`${REP}demand_queue`]: () => {
      check(MODULE, 'read')
      return { rows: [], counts: { open: 0, verified: 0, air: 0, call_off: 0, min_max: 0 }, caps: { warehouse: can('write'), buyer: can('create'), approver: can('approve') } }
    },
    [`${REP}rules_board`]: () => {
      check(MODULE, 'read')
      return { rules: [], candidates: [{ item: ITEM, item_name: ITEM_NAME }], caps: { write: can('write') } }
    },
    [`${HUB}pool_board`]: poolBoard,
    [`${HUB}pool_detail`]: poolDetail,
    [`${HUB}lock_and_create_po`]: lockAndCreatePo,
  }
}

