import type { JobAction, JobStage, LotInfo, StocktakeState, StocktakeVarianceRow, TransferState, WaveState } from './types'

const DEC = /^\d+(\.\d{1,6})?$/
const SCALE = 6

/** Chuỗi thập phân không âm -> số nguyên nhân 10^6 (null nếu sai định dạng). */
export function toScaled(text: string): bigint | null {
  const t = text.trim()
  if (!DEC.test(t)) return null
  const [i = '0', f = ''] = t.split('.')
  return BigInt(i) * 10n ** BigInt(SCALE) + BigInt(f.padEnd(SCALE, '0'))
}

export function fromScaled(v: bigint): string {
  const neg = v < 0n
  const a = neg ? -v : v
  const s = a.toString().padStart(SCALE + 1, '0')
  const frac = s.slice(-SCALE).replace(/0+$/, '')
  const out = frac === '' ? s.slice(0, -SCALE) : `${s.slice(0, -SCALE)}.${frac}`
  return neg ? `-${out}` : out
}

/** Số lượng phải > 0; trả chuỗi chuẩn hoá hoặc null. */
export function parsePositiveQty(text: string): string | null {
  const v = toScaled(text)
  return v !== null && v > 0n ? fromScaled(v) : null
}

/** Mirror `issuing.fefo_key`: hạn sớm trước, không hạn cuối, cùng hạn tồn nhiều trước, rồi theo mã lô. */
export function fefoSort(lots: readonly LotInfo[], today: string): LotInfo[] {
  const eligible = lots.filter((l) => (toScaled(l.qty) ?? 0n) > 0n && (l.expiry === null || l.expiry >= today))
  return [...eligible].sort((a, b) => {
    const ea = a.expiry ?? '9999-12-31'
    const eb = b.expiry ?? '9999-12-31'
    if (ea !== eb) return ea < eb ? -1 : 1
    const qa = toScaled(a.qty) ?? 0n
    const qb = toScaled(b.qty) ?? 0n
    if (qa !== qb) return qa > qb ? -1 : 1
    return a.lot < b.lot ? -1 : a.lot > b.lot ? 1 : 0
  })
}

/** Chênh lệch kiểm kê = đếm - sổ; chỉ các dòng lệch (mirror compute_variances). */
export function stocktakeDiffs(rows: readonly StocktakeVarianceRow[]): { row: StocktakeVarianceRow; diff: string }[] {
  const out: { row: StocktakeVarianceRow; diff: string }[] = []
  for (const row of rows) {
    const b = toScaled(row.book)
    const c = toScaled(row.counted)
    if (b === null || c === null || b === c) continue
    out.push({ row, diff: fromScaled(c - b) })
  }
  return out
}

export function transferActions(state: TransferState): readonly string[] {
  switch (state) {
    case 'DRAFT':
      return ['dispatch']
    case 'IN_TRANSIT':
      return ['receive', 'close_short', 'cancel']
    default:
      return []
  }
}

const WAVE_NEXT: Readonly<Record<WaveState, readonly WaveState[]>> = {
  DRAFT: ['RELEASED', 'CANCELLED'],
  RELEASED: ['PICKING', 'CANCELLED'],
  PICKING: ['DONE'],
  DONE: [],
  CANCELLED: [],
}
export function waveNext(state: WaveState): readonly WaveState[] {
  return WAVE_NEXT[state]
}

const STOCKTAKE_NEXT: Readonly<Record<StocktakeState, readonly StocktakeState[]>> = {
  DRAFT: ['COUNTING', 'CANCELLED'],
  COUNTING: ['PENDING_APPROVAL', 'CANCELLED'],
  PENDING_APPROVAL: ['APPROVED', 'COUNTING', 'CANCELLED'],
  APPROVED: ['ADJUSTED'],
  ADJUSTED: [],
  CANCELLED: [],
}
export function stocktakeNext(state: StocktakeState): readonly StocktakeState[] {
  return STOCKTAKE_NEXT[state]
}

/** Người lập không được duyệt phiếu của mình (server vẫn kiểm; FE chỉ ẩn nút). */
export function canApproveStocktake(creator: string, user: string): boolean {
  return creator !== user
}

export const JOB_DISPLAY_ORDER: readonly JobStage[] = ['Chờ gửi', 'Cần soạn', 'Đã soạn', 'Đang giao', 'Giao lỗi']

const JOB_ACTIONS: Readonly<Record<JobStage, readonly JobAction[]>> = {
  'Cần soạn': ['pick_done', 'ship', 'cancel'],
  'Đã soạn': ['pick_done', 'ship', 'cancel'],
  'Chờ gửi': ['resend', 'cancel'],
  'Đang giao': ['delivered', 'delivery_failed'],
  'Hoàn tất': [],
  'Giao lỗi': [],
  'Hủy': [],
}
export function jobActions(stage: JobStage): readonly JobAction[] {
  return JOB_ACTIONS[stage]
}

export function sortJobs<T extends { readonly stage: JobStage }>(jobs: readonly T[]): T[] {
  const rank = (s: JobStage): number => {
    const i = JOB_DISPLAY_ORDER.indexOf(s)
    return i === -1 ? JOB_DISPLAY_ORDER.length : i
  }
  return [...jobs].sort((a, b) => rank(a.stage) - rank(b.stage))
}

/** Đỏ < 180 ngày, vàng < 270 ngày (mirror `expiry_band`). */
export function expiryBand(expiry: string | null, today: string): 'none' | 'red' | 'yellow' | 'ok' {
  if (expiry === null) return 'none'
  const days = Math.floor((Date.parse(expiry) - Date.parse(today)) / 86_400_000)
  if (days < 180) return 'red'
  if (days < 270) return 'yellow'
  return 'ok'
}
