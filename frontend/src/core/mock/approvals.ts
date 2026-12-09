/** Mock mod_approvals: luồng duyệt tuần tự, T5 (CEO) không bao giờ tự duyệt, ủy quyền có thời hạn, phiếu công tác. */
import { check, comment, DT, DEFAULT_LEVELS, fail, find, insert, load, nowMs, rows, s, save, stamp, effectiveModules, type Db, type Doc, type Handler } from './db'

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

export const OPEN = ['PENDING', 'PENDING_CEO_T5']
const MAX_TRIP_DAYS = 62

/** Hook theo loại chứng từ gốc khi phiếu duyệt chốt (mô phỏng event bus ở backend thật). */
export const onResolved: Record<string, (db: Db, ref: Doc, approved: boolean) => void> = {}

function requestStatus(f: Flow): string {
  if (f.status !== 'PENDING') return f.status
  return f.current === f.levels.length - 1 ? 'PENDING_CEO_T5' : 'PENDING'
}

function approvalErr(msg: string): never {
  return fail('ERR_APPROVAL', 409, msg)
}

export function createApproval(db: Db, refDoctype: string, refName: string, amount: string, requester: string, levels: string[][], slaHours: number, extra: Record<string, unknown> = {}): Doc {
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
    DT.approval,
    { ref_doctype: refDoctype, ref_name: refName, requester, amount, flow_json: JSON.stringify(flow), current_level: 0, status: requestStatus(flow), sla_deadline: deadline, audit_json: '[]', ...extra },
    requester,
  )
}

function activeDelegations(db: Db, delegate: string): { delegator: string }[] {
  const t = nowMs(db)
  return rows(db, DT.delegation)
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

function act(name: string, approve: boolean): Record<string, unknown> {
  const actor = check('mod_approvals', 'approve')
  const db = load()
  const doc = find(db, DT.approval, name)
  if (!OPEN.includes(String(doc['status']))) approvalErr(`request already ${String(doc['status'])}`)
  const flow = JSON.parse(String(doc['flow_json'])) as Flow
  const audit = JSON.parse(String(doc['audit_json'])) as Audit[]
  if (actor === flow.requester) approvalErr('requester cannot decide own document')
  if (audit.some((a) => a.actor === actor) || flow.approvals.some((x) => x.includes(actor))) approvalErr('actor already acted on this flow (four-eyes)')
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
    const ref = rows(db, String(doc['ref_doctype'])).find((r) => r.name === doc['ref_name'])
    if (ref && ref['status'] === 'Pending Approval') {
      ref['status'] = flow.status === 'APPROVED' ? 'Approved' : 'Rejected'
      onResolved[String(doc['ref_doctype'])]?.(db, ref, flow.status === 'APPROVED')
      comment(db, String(doc['ref_doctype']), ref.name, actor, flow.status === 'APPROVED' ? 'Đã duyệt đủ các cấp' : 'Bị từ chối')
    }
  }
  comment(db, DT.approval, name, actor, approve ? 'Đã duyệt' : 'Đã từ chối')
  save(db)
  return { name, status: doc['status'], current_level: doc['current_level'] }
}

export function approvalsEnabled(): boolean {
  return effectiveModules()['mod_approvals'] === true
}

const A = 'vita_erp.modules.approvals.api.endpoints.'

function utcDay(text: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (!m) return fail('ERR_INVALID_INPUT', 400, `invalid isoformat string: ${text}`)
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

export function approvalHandlers(): Record<string, Handler> {
  return {
    [`${A}my_queue`]: () => {
      const user = check('mod_approvals', 'read')
      const db = load()
      const items = rows(db, DT.approval)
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
      // Server kiểm tham chiếu và tự dựng luồng duyệt; client không còn gửi `levels`.
      const refDoctype = s(a['ref_doctype'])
      const refName = s(a['ref_name'])
      if (refDoctype === '' || refName === '') approvalErr('ref_doctype and ref_name are required')
      const doc = createApproval(db, refDoctype, refName, s(a['amount']), user, DEFAULT_LEVELS, Number(a['sla_hours'] ?? 48))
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
      const doc = insert(db, DT.delegation, { delegator: user, delegate, valid_from: from, valid_to: to, reason: s(a['reason']) }, user)
      save(db)
      return { name: doc.name }
    },
    /** Phiếu công tác = phiếu duyệt loại BUSINESS_TRIP của chính người gọi (trip_service.submit_business_trip). */
    [`${A}submit_business_trip`]: (a) => {
      const user = check('mod_approvals', 'create')
      const from = s(a['trip_from'])
      const to = s(a['trip_to'])
      const days = (utcDay(to) - utcDay(from)) / 86_400_000 + 1
      if (days < 1) approvalErr('trip_to before trip_from')
      if (days > MAX_TRIP_DAYS) approvalErr(`trip longer than ${MAX_TRIP_DAYS} days`)
      const db = load()
      // Server tự dựng luồng duyệt từ cấu hình; client chỉ gửi trip_from/trip_to, không có tham số levels.
      const doc = createApproval(db, 'BUSINESS_TRIP', `${user}:${from}:${to}`, '0', user, DEFAULT_LEVELS, 48, { ticket_type: 'BUSINESS_TRIP', trip_from: from, trip_to: to })
      save(db)
      return { name: doc.name }
    },
  }
}
