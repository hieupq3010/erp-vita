import { callMethod, callRead, listDocs } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { OpResult } from './types'
import type {
  CashOverview,
  ExpiringRow,
  InboundLineIn,
  InboundRow,
  InboundSim,
  IssueLineIn,
  IssueQueueRow,
  IssueSim,
  JobDetail,
  JobsBoard,
  OwnerStock,
  ReorderRow,
  SerialCheck,
  TransferDoc,
  TripView,
  WaveCandidate,
  WaveRow,
  WaveSim,
} from './wmsTypes'
import { parseTransfer } from './wmsLogic'

const M = 'mod_inventory_ops'
const w = (fn: string): string => methodPath(M, `wms.${fn}`)
const o = (fn: string): string => methodPath(M, `inventory_ops.${fn}`)
const js = (v: unknown): string => JSON.stringify(v)

/** Tên kho đọc qua REST; không có quyền đọc thì trả rỗng để màn dùng ô nhập tay. */
export async function loadWarehouses(): Promise<string[]> {
  try {
    const rows = await listDocs<{ name: string }>('Warehouse', { is_group: '0' }, { fields: ['name'], limit: 100 })
    return rows.map((r) => r.name)
  } catch {
    return []
  }
}

// ---- việc kho
export const listJobs = (owner: string, shipMethod: string): Promise<JobsBoard> => callRead<JobsBoard>(w('list_jobs'), { owner, ship_method: shipMethod })
export const jobDetail = (name: string): Promise<JobDetail> => callRead<JobDetail>(w('job_detail'), { name })
export const setShipping = (name: string, carrier: string, tracking: string, fee: string, feePayer: string): Promise<OpResult> =>
  callMethod<OpResult>(w('set_shipping'), { name, carrier, tracking, fee, fee_payer: feePayer })
export const finishJob = (name: string, action: 'delivered' | 'delivery_failed', args: Readonly<Record<string, unknown>>): Promise<OpResult> =>
  callMethod<OpResult>(w('finish_job'), { name, action, args: js(args) })

// ---- xuất / nhận
export const issueQueue = (warehouse: string): Promise<IssueQueueRow[]> => callRead<IssueQueueRow[]>(w('issue_queue'), { warehouse })
export const simulateIssueLines = (warehouse: string, lines: readonly IssueLineIn[]): Promise<IssueSim> =>
  callRead<IssueSim>(w('simulate_issue_lines'), { warehouse, lines: js(lines) })
export const postIssueLines = (warehouse: string, lines: readonly IssueLineIn[], requestId: string, job: string): Promise<OpResult> =>
  callMethod<OpResult>(w('post_issue_lines'), { warehouse, lines: js(lines), request_id: requestId, job })
export const inboundList = (warehouse: string): Promise<InboundRow[]> => callRead<InboundRow[]>(w('inbound_list'), { warehouse })
export const checkSerials = (name: string, item: string, scanned: readonly string[]): Promise<SerialCheck> =>
  callRead<SerialCheck>(w('check_serials'), { name, item, scanned: js(scanned) })
export const simulateInbound = (name: string, lines: readonly InboundLineIn[]): Promise<InboundSim> =>
  callRead<InboundSim>(w('simulate_inbound'), { name, lines: js(lines) })
export const receiveInbound = (name: string, lines: readonly InboundLineIn[], requestId: string): Promise<OpResult> =>
  callMethod<OpResult>(w('receive_inbound'), { name, lines: js(lines), request_id: requestId })

// ---- điều chuyển (API sẵn có của inventory_ops)
export async function listTransfers(): Promise<TransferDoc[]> {
  const rows = await listDocs<{ name: string; status: string; payload: string }>('Vita Inventory Op', { op_type: 'TRANSFER' }, { fields: ['name', 'status', 'payload'], orderBy: 'modified desc', limit: 100 })
  return rows.flatMap((r) => {
    const t = parseTransfer(r.name, r.status, r.payload)
    return t === null ? [] : [t]
  })
}
export const createTransfer = (source: string, dest: string, lines: readonly { item: string; lot: string; qty: string }[]): Promise<OpResult> =>
  callMethod<OpResult>(o('create_transfer'), { source, dest, lines: js(lines) })
export const transferStep = (name: string, step: 'dispatch_transfer'): Promise<OpResult> => callMethod<OpResult>(o(step), { name })
export const receiveTransfer = (name: string, received: readonly { item: string; lot: string; qty: string }[]): Promise<OpResult> =>
  callMethod<OpResult>(o('receive_transfer'), { name, received: js(received) })
export const closeTransfer = (name: string, cancel: boolean): Promise<OpResult> => callMethod<OpResult>(o('close_transfer'), { name, cancel: cancel ? 1 : 0 })

// ---- cảnh báo / tồn theo chủ hàng
export const expiringBatches = (warehouse: string, days: number): Promise<ExpiringRow[]> => callRead<ExpiringRow[]>(w('expiring_batches'), { warehouse, days })
export const belowReorder = (warehouse: string): Promise<ReorderRow[]> => callRead<ReorderRow[]>(w('below_reorder'), { warehouse })
export const stockByOwner = (warehouse: string): Promise<OwnerStock[]> => callRead<OwnerStock[]>(w('stock_by_owner'), { warehouse })

// ---- soạn gộp
export const waveCandidates = (warehouse: string): Promise<WaveCandidate[]> => callRead<WaveCandidate[]>(w('wave_candidates'), { warehouse })
export const simulateWaveJobs = (warehouse: string, jobs: readonly string[]): Promise<WaveSim> => callRead<WaveSim>(w('simulate_wave_jobs'), { warehouse, jobs: js(jobs) })
export const createWaveJobs = (warehouse: string, jobs: readonly string[]): Promise<OpResult> => callMethod<OpResult>(w('create_wave_jobs'), { warehouse, jobs: js(jobs) })
export const waveDetail = (name: string): Promise<WaveSim & { readonly name: string; readonly status: string }> => callRead(w('wave_detail'), { name })
export const listWaves =(): Promise<WaveRow[]> => callRead<WaveRow[]>(w('list_waves'), {})
export const advanceWave = (name: string, to: string): Promise<OpResult> => callMethod<OpResult>(o('advance_wave'), { name, to })

// ---- chuyến tự giao
export const listTrips = (): Promise<TripView[]> => callRead<TripView[]>(w('list_trips'), {})
export const createTrip = (driver: string, plate: string): Promise<OpResult> => callMethod<OpResult>(w('create_trip'), { driver, plate })
export const tripAddJob = (trip: string, job: string): Promise<TripView> => callMethod<TripView>(w('trip_add_job'), { trip, job })
export const tripRemoveJob = (trip: string, job: string): Promise<TripView> => callMethod<TripView>(w('trip_remove_job'), { trip, job })
export const tripMoveJob = (trip: string, job: string, index: number): Promise<TripView> => callMethod<TripView>(w('trip_move_job'), { trip, job, index })

// ---- bàn giao tiền
export const cashOverview = (): Promise<CashOverview> => callRead<CashOverview>(w('cash_overview'), {})
export const createHandover = (owner: string, amount: string, receiver: string, note: string): Promise<OpResult> =>
  callMethod<OpResult>(w('create_handover'), { owner, amount, receiver, note })
export const decideHandover = (name: string, accept: boolean): Promise<OpResult> => callMethod<OpResult>(w('decide_handover'), { name, accept: accept ? 1 : 0 })
