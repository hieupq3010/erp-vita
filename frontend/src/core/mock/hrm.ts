/**
 * Mock mod_hrm: check-in offline (Haversine trên Vita Geofence, không geocoding ngoài), chấm công ngày,
 * nghỉ phép giữ chỗ quỹ khi gửi, đã dùng khi duyệt, hoàn khi từ chối hoặc huỷ.
 */
import { stringToCents } from '../money'
import { approvalsEnabled, createApproval, onResolved } from './approvals'
import { check, comment, DEFAULT_LEVELS, DT, fail, find, insert, load, rows, s, save, stamp, today, type Args, type Db, type Doc, type Handler } from './db'

const H = 'vita_erp.modules.hrm.api.hrm.'
const ANNUAL = 'Phép năm'
const EARTH_RADIUS_M = 6_371_000

function haversine(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const rad = (d: number): number => (d * Math.PI) / 180
  const a = Math.sin(rad(lat2 - lat1) / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(rad(lng2 - lng1) / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(a)))
}

function coord(raw: unknown, lo: number, hi: number): number {
  const n = Number(s(raw))
  if (s(raw) === '' || !Number.isFinite(n)) return fail('ERR_INVALID_INPUT', 400, 'non-finite coordinate')
  if (n < lo || n > hi) return fail('ERR_INVALID_INPUT', 400, 'coordinate out of range')
  return n
}

function dateMs(text: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (!m) return fail('ERR_INVALID_INPUT', 400, `invalid isoformat string: ${text}`)
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

/** Mirror domain.leave.leave_days: ngày làm việc T2-T6, nửa ngày ở đầu/cuối trừ 0.5. Trả số "xu" (x100). */
function leaveDaysCents(from: string, to: string, fromHalf: boolean, toHalf: boolean): number {
  const a = dateMs(from)
  const b = dateMs(to)
  if (b < a) return fail('ERR_INVALID_INPUT', 400, 'end before start')
  let n = 0
  for (let t = a; t <= b; t += 86_400_000) {
    const wd = new Date(t).getUTCDay()
    if (wd === 0 || wd === 6) continue
    n += 100
    if (t === a && fromHalf) n -= 50
    if (t === b && toHalf && !(t === a && fromHalf)) n -= 50
  }
  return n
}

const flag = (v: unknown): boolean => v === true || v === 1 || v === '1' || s(v).toLowerCase() === 'true'
const dec = (cents: number): string => (cents % 100 === 0 ? String(cents / 100) : (cents / 100).toFixed(2))
const cents = (v: unknown): number => Number(stringToCents(s(v) || '0') ?? 0n)

function balanceRow(db: Db, user: string, year: number): Doc | undefined {
  return rows(db, DT.balance).find((r) => r['employee'] === user && Number(r['year']) === year)
}

function numbers(row: Doc | undefined): Record<'carryover' | 'accrued_ytd' | 'approved_used' | 'pending_reserved' | 'remaining', number> {
  const c = (k: string): number => (row ? cents(row[k]) : 0)
  const out = { carryover: c('carryover'), accrued_ytd: c('accrued_ytd'), approved_used: c('approved_used'), pending_reserved: c('pending_reserved'), remaining: 0 }
  out.remaining = out.carryover + out.accrued_ytd - out.approved_used - out.pending_reserved
  return out
}

interface Plan {
  days: number
  year: number
  remainingAfter: number
  chain: string[]
  paid: boolean
}

function plan(db: Db, user: string, a: Args): Plan {
  const from = s(a['from_date'])
  const to = s(a['to_date'])
  const days = leaveDaysCents(from, to, flag(a['from_half']), flag(a['to_half']))
  if (days <= 0) fail('ERR_INVALID_INPUT', 400, 'no working days in range')
  const year = Number(from.slice(0, 4))
  if (year !== Number(to.slice(0, 4))) fail('ERR_INVALID_INPUT', 400, 'leave request must not span two years')
  const paid = s(a['leave_type']) === ANNUAL
  const nums = numbers(balanceRow(db, user, year))
  let left = nums.remaining
  if (paid) {
    left = nums.remaining - days
    if (left < 0) fail('ERR_LEAVE_BALANCE', 409, `request ${dec(days)} exceeds remaining ${dec(nums.remaining)}`)
  }
  return { days, year, remainingAfter: left, chain: ['manager@vita', 'director@vita'].filter((u) => u !== user), paid }
}

function planOut(p: Plan): Record<string, unknown> {
  return { days: dec(p.days), year: p.year, remaining_after: dec(p.remainingAfter), chain: p.chain }
}

type Move = 'reserve' | 'approve' | 'reject' | 'release_approved'

function moveBalance(db: Db, user: string, year: number, days: number, action: Move): void {
  const row = balanceRow(db, user, year)
  if (!row) return
  let used = cents(row['approved_used'])
  let pend = cents(row['pending_reserved'])
  if (action === 'reserve') pend += days
  else if (action === 'approve') [used, pend] = [used + days, pend - days]
  else if (action === 'reject') pend -= days
  else used -= days
  if (used < 0 || pend < 0) fail('ERR_INVARIANT', 409, 'leave_balance.non_negative')
  Object.assign(row, { approved_used: dec(used), pending_reserved: dec(pend) })
}

function settle(db: Db, req: Doc, approved: boolean): void {
  if (req['leave_type'] === ANNUAL) moveBalance(db, s(req['employee']), Number(s(req['from_date']).slice(0, 4)), cents(req['days']), approved ? 'approve' : 'reject')
}
// Phiếu duyệt chốt -> chuyển quỹ phép (cùng quy tắc `_finalize` của leave_service).
onResolved[DT.leave] = settle

function dayStatus(db: Db, user: string, day: string): Record<string, unknown> {
  const punches = rows(db, DT.checkin).filter((c) => c['employee'] === user && s(c['time']).startsWith(day))
  const times = punches.map((c) => Date.parse(`${s(c['time']).replace(' ', 'T')}Z`)).sort((x, y) => x - y)
  const deduped = times.filter((t, i) => i === 0 || t - (times[i - 1] ?? 0) >= 60_000)
  const wd = new Date(dateMs(day)).getUTCDay()
  const isToday = day === today(db)
  const onLeave = rows(db, DT.leave).some((r) => r['employee'] === user && r['status'] === 'Approved' && s(r['from_date']) <= day && day <= s(r['to_date']))
  const onTrip = rows(db, DT.approval).some((r) => r['ticket_type'] === 'BUSINESS_TRIP' && r['requester'] === user && r['status'] === 'APPROVED' && s(r['trip_from']) <= day && day <= s(r['trip_to']))
  let status: string
  let cong = '0'
  let hours = 0
  let explain = false
  if (wd === 0 || wd === 6) status = punches.length > 0 ? 'Làm cuối tuần' : 'Cuối tuần'
  else if (onTrip) [status, cong] = ['Công tác', '1']
  else if (onLeave) status = 'Nghỉ phép'
  else if (deduped.length === 0) [status, explain] = isToday ? ['Chưa chấm', false] : ['Vắng', true]
  else if (deduped.length === 1) [status, explain] = isToday ? ['Đang làm', false] : ['Thiếu chấm ra', true]
  else {
    hours = ((deduped[deduped.length - 1] ?? 0) - (deduped[0] ?? 0)) / 3_600_000
    ;[status, cong, explain] = hours >= 6.5 ? ['Đủ công', '1', false] : hours >= 3.5 ? ['Nửa công', '0.5', true] : ['Thiếu giờ', '0', true]
  }
  return {
    date: day,
    status,
    cong,
    cong_leave: status === 'Nghỉ phép' ? '1' : '0',
    late_min: 0,
    early_min: 0,
    hours: hours.toFixed(2),
    needs_explanation: explain,
    punches: punches.length,
  }
}

export function hrmHandlers(): Record<string, Handler> {
  return {
    [`${H}checkin`]: (a) => {
      const user = check('mod_hrm', 'create')
      // Chữ ký backend: checkin(lat, lng, accuracy=None). Khoá thừa (địa chỉ...) làm Frappe báo TypeError.
      const extra = Object.keys(a).filter((k) => !['lat', 'lng', 'accuracy'].includes(k))
      if (extra.length > 0) fail('ERR_BAD_ARGUMENT', 400, `unexpected argument: ${extra.join(', ')}`)
      const lat = coord(a['lat'], -90, 90)
      const lng = coord(a['lng'], -180, 180)
      const db = load()
      let best: { d: number; name: string; radius: number } | null = null
      for (const f of rows(db, DT.geofence)) {
        const d = haversine(lat, lng, Number(f['lat']), Number(f['lng']))
        if (best === null || d < best.d) best = { d, name: s(f['geofence_name']), radius: Number(f['radius_m']) }
      }
      const inside = best !== null && best.d <= best.radius
      const dist = best?.d ?? 0
      const doc = insert(db, DT.checkin, { employee: user, time: stamp(db), lat, lng, accuracy_m: 0, inside_geofence: inside ? 1 : 0, geofence: best?.name ?? '', distance_m: dist }, user)
      save(db)
      return { name: doc.name, inside_geofence: inside, geofence: best?.name ?? null, distance_m: Math.round(dist * 10) / 10, geocoding_queued: false }
    },
    [`${H}my_day`]: (a) => {
      const user = check('mod_hrm', 'read')
      const db = load()
      return dayStatus(db, user, s(a['date']) || today(db))
    },
    [`${H}my_balance`]: (a) => {
      const user = check('mod_hrm', 'read')
      const db = load()
      const year = a['year'] ? Number(a['year']) : Number(today(db).slice(0, 4))
      const n = numbers(balanceRow(db, user, year))
      return { year, carryover: dec(n.carryover), accrued_ytd: dec(n.accrued_ytd), approved_used: dec(n.approved_used), pending_reserved: dec(n.pending_reserved), remaining: dec(n.remaining) }
    },
    [`${H}simulate_leave_request`]: (a) => {
      const user = check('mod_hrm', 'read')
      return planOut(plan(load(), user, a))
    },
    [`${H}request_leave`]: (a) => {
      const user = check('mod_hrm', 'create')
      const db = load()
      const from = s(a['from_date'])
      const to = s(a['to_date'])
      const overlap = rows(db, DT.leave).find((r) => r['employee'] === user && ['Pending Approval', 'Approved'].includes(s(r['status'])) && s(r['from_date']) <= to && s(r['to_date']) >= from)
      if (overlap) fail('ERR_INVALID_INPUT', 400, `overlaps existing request ${overlap.name}`)
      const p = plan(db, user, a)
      const req = insert(db, DT.leave, { employee: user, leave_type: s(a['leave_type']), from_date: from, to_date: to, from_half: flag(a['from_half']) ? 1 : 0, to_half: flag(a['to_half']) ? 1 : 0, days: dec(p.days), status: 'Pending Approval' }, user)
      if (p.paid) moveBalance(db, user, p.year, p.days, 'reserve')
      if (approvalsEnabled()) createApproval(db, DT.leave, req.name, dec(p.days), user, DEFAULT_LEVELS, 48)
      else {
        req['status'] = 'Approved' // ApprovalPort null-object: module duyệt tắt -> duyệt thẳng
        settle(db, req, true)
      }
      comment(db, DT.leave, req.name, user, 'Tạo đơn nghỉ')
      save(db)
      return { name: req.name, status: req['status'], ...planOut(p) }
    },
    [`${H}decide_leave`]: (a) => {
      const user = check('mod_hrm', 'approve')
      const db = load()
      const req = find(db, DT.leave, s(a['name']))
      if (req.owner === user) fail('ERR_PERMISSION_DENIED', 403, 'self-approval forbidden')
      if (req['status'] !== 'Pending Approval') fail('ERR_INVALID_INPUT', 400, `request is ${s(req['status'])}`)
      const ok = flag(a['approve'])
      settle(db, req, ok)
      req['status'] = ok ? 'Approved' : 'Rejected'
      comment(db, DT.leave, req.name, user, ok ? 'Đã duyệt' : 'Đã từ chối')
      save(db)
      return { name: req.name, status: req['status'] }
    },
    [`${H}cancel_leave`]: (a) => {
      const user = check('mod_hrm', 'cancel')
      const db = load()
      const req = find(db, DT.leave, s(a['name']))
      const status = s(req['status'])
      if (status !== 'Pending Approval' && status !== 'Approved') fail('ERR_INVALID_INPUT', 400, `cannot cancel request in status ${status}`)
      if (req['leave_type'] === ANNUAL) moveBalance(db, s(req['employee']), Number(s(req['from_date']).slice(0, 4)), cents(req['days']), status === 'Approved' ? 'release_approved' : 'reject')
      req['status'] = 'Rejected' // DocType chưa có trạng thái Cancelled
      comment(db, DT.leave, req.name, user, 'Cancelled')
      save(db)
      return { name: req.name, status: 'Rejected' }
    },
  }
}
