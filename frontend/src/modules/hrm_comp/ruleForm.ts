/**
 * Form soạn quy tắc lương <-> định nghĩa JSON gửi `comp_rule_save`. Hàm thuần, tiền/tỷ lệ là chuỗi thập phân
 * (không float). Các trường phức tạp form chưa sửa được (mix, hệ số, xử lý theo CIR, sàn có điều kiện...) được giữ
 * nguyên từ `base` khi sửa một quy tắc có sẵn, không bị mất khi lưu bản mới.
 */
import { parseDec } from '../../core/money'
import type { RuleVersion } from './types'

export const RULE_KINDS = ['PERCENT', 'TIERED', 'BRACKET', 'FIXED', 'PER_UNIT'] as const
export type RuleKindId = (typeof RULE_KINDS)[number]
export const GATE_OPS = ['<', '<=', '>', '>=', '=='] as const

export const RULE_KIND_LABEL: Readonly<Record<RuleKindId, string>> = {
  PERCENT: 'Phần trăm theo chỉ tiêu',
  TIERED: 'Lũy tiến theo bậc',
  BRACKET: 'Thưởng theo mốc',
  FIXED: 'Số tiền cố định',
  PER_UNIT: 'Theo đơn vị',
}

export interface GateForm {
  metric: string
  op: string
  value: string
}
export interface TierForm {
  upto: string
  value: string
}
export interface RuleForm {
  code: string
  kind: RuleKindId
  effective_from: string
  metric: string
  positions: string[]
  rate: string
  floor: string
  cap: string
  gates: GateForm[]
  tiers: TierForm[]
  /** Phần định nghĩa form không sửa được: giữ nguyên khi lưu. */
  base: Record<string, unknown>
}

const OWNED = ['code', 'kind', 'effective_from', 'metric', 'positions', 'rate', 'floor', 'cap', 'gates', 'tiers'] as const
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$/
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/

export const isRuleKind = (v: string): v is RuleKindId => (RULE_KINDS as readonly string[]).includes(v)

export function emptyForm(today: string): RuleForm {
  return { code: '', kind: 'PERCENT', effective_from: today, metric: '', positions: [], rate: '', floor: '', cap: '', gates: [], tiers: [], base: {} }
}

const str = (v: unknown): string => (v === null || v === undefined ? '' : String(v))

function list(v: unknown): Record<string, unknown>[] {
  return Array.isArray(v) ? (v as Record<string, unknown>[]) : []
}

/** Từ một phiên bản có sẵn: sửa = tạo bản MỚI (ngày hiệu lực mới), nên form bắt đầu bằng ngày hôm nay. */
export function formFromVersion(v: RuleVersion, today: string): RuleForm {
  const d = v.definition
  const base: Record<string, unknown> = {}
  for (const [k, val] of Object.entries(d)) if (!(OWNED as readonly string[]).includes(k)) base[k] = val
  return {
    code: v.code,
    kind: isRuleKind(v.kind) ? v.kind : 'PERCENT',
    effective_from: today,
    metric: str(d['metric']),
    positions: Array.isArray(d['positions']) ? (d['positions'] as unknown[]).map(String) : [],
    rate: str(d['rate']),
    floor: str(d['floor']),
    cap: str(d['cap']),
    gates: list(d['gates']).map((g) => ({ metric: str(g['metric']), op: str(g['op']) || '>=', value: str(g['value']) })),
    tiers: list(d['tiers']).map((t) => ({ upto: str(t['upto']), value: str(t['value']) })),
    base,
  }
}

const needsRate = (k: RuleKindId): boolean => k === 'PERCENT' || k === 'PER_UNIT' || k === 'FIXED'
const needsTiers = (k: RuleKindId): boolean => k === 'TIERED' || k === 'BRACKET'
const needsMetric = (k: RuleKindId): boolean => k !== 'FIXED'

export const showRate = needsRate
export const showTiers = needsTiers

export function validateForm(f: RuleForm): Record<string, string> {
  const e: Record<string, string> = {}
  if (!CODE_RE.test(f.code.trim())) e['code'] = 'Mã gồm chữ, số, . _ - (tối đa 60 ký tự).'
  if (!DATE_RE.test(f.effective_from)) e['effective_from'] = 'Ngày hiệu lực dạng YYYY-MM-DD.'
  if (needsMetric(f.kind) && f.metric.trim() === '') e['metric'] = 'Nhập chỉ tiêu tính (ví dụ: doanh_thu).'
  const nonNeg = (v: string): boolean => {
    const d = parseDec(v)
    return d !== null && d.n >= 0n
  }
  if (needsRate(f.kind) && !nonNeg(f.rate)) e['rate'] = 'Nhập số không âm.'
  if (f.floor.trim() !== '' && !nonNeg(f.floor)) e['floor'] = 'Sàn phải là số không âm.'
  if (f.cap.trim() !== '' && !nonNeg(f.cap)) e['cap'] = 'Trần phải là số không âm.'
  if (f.floor.trim() !== '' && f.cap.trim() !== '' && nonNeg(f.floor) && nonNeg(f.cap) && cmp(f.floor, f.cap) > 0) e['cap'] = 'Trần phải lớn hơn hoặc bằng sàn.'
  f.gates.forEach((g, i) => {
    if (g.metric.trim() === '' || parseDec(g.value) === null) e[`gate${i}`] = 'Điều kiện cần chỉ tiêu và giá trị số.'
  })
  if (needsTiers(f.kind)) {
    const t = f.tiers
    if (t.length === 0) e['tiers'] = 'Cần ít nhất một bậc.'
    let prev: string | null = null
    t.forEach((x, i) => {
      const last = i === t.length - 1
      if (last && x.upto.trim() !== '') e['tiers'] = 'Bậc cuối để trống cận trên (không giới hạn).'
      if (!last && !nonNeg(x.upto)) e['tiers'] = 'Mọi bậc trừ bậc cuối cần cận trên là số không âm.'
      if (!last && prev !== null && nonNeg(x.upto) && cmp(x.upto, prev) <= 0) e['tiers'] = 'Cận trên phải tăng dần.'
      if (!last && nonNeg(x.upto)) prev = x.upto
      const keepMix = x.value.trim() === '' && f.kind === 'TIERED' && Array.isArray(f.base['mix']) && (f.base['mix'] as unknown[]).length > 0
      if (!keepMix && !nonNeg(x.value)) e['tiers'] = 'Mỗi bậc cần giá trị số không âm.'
    })
  }
  return e
}

/** So sánh hai chuỗi thập phân không âm (BigInt trên cùng thang). */
export function cmp(a: string, b: string): number {
  const x = parseDec(a)
  const y = parseDec(b)
  if (x === null || y === null) return 0
  const s = Math.max(x.s, y.s)
  const xa = x.n * 10n ** BigInt(s - x.s)
  const ya = y.n * 10n ** BigInt(s - y.s)
  return xa === ya ? 0 : xa > ya ? 1 : -1
}

const dec = (v: string): string => v.trim()

export function buildDefinition(f: RuleForm): Record<string, unknown> {
  const d: Record<string, unknown> = { ...f.base, code: f.code.trim(), kind: f.kind, effective_from: f.effective_from }
  if (needsMetric(f.kind)) d['metric'] = f.metric.trim()
  else delete d['metric']
  d['positions'] = [...f.positions]
  if (needsRate(f.kind)) d['rate'] = dec(f.rate)
  else delete d['rate']
  if (f.floor.trim() !== '') d['floor'] = dec(f.floor)
  else delete d['floor']
  if (f.cap.trim() !== '') d['cap'] = dec(f.cap)
  else delete d['cap']
  d['gates'] = f.gates.map((g) => ({ metric: g.metric.trim(), op: g.op, value: dec(g.value) }))
  if (needsTiers(f.kind)) d['tiers'] = f.tiers.map((t) => ({ upto: t.upto.trim() === '' ? null : dec(t.upto), value: t.value.trim() === '' ? null : dec(t.value) }))
  else delete d['tiers']
  return d
}

/** Chỉ tiêu (metric) mà quy tắc đang soạn đọc: dựng đúng các ô nhập cho màn Mô phỏng. */
export function metricsOf(f: RuleForm): string[] {
  const names = new Set<string>()
  const add = (n: unknown): void => void (typeof n === 'string' && n !== '' && names.add(n))
  if (needsMetric(f.kind)) add(f.metric.trim())
  f.gates.forEach((g) => add(g.metric.trim()))
  for (const k of ['mix_total_metric', 'multiplier_metric', 'disposition_metric']) add(f.base[k])
  list(f.base['mix']).forEach((m) => add(m['metric']))
  list(f.base['floor_gates']).forEach((m) => add(m['metric']))
  return [...names].sort()
}

/** Tóm tắt một dòng cho bảng quy tắc. */
export function describeRule(v: RuleVersion): string {
  const d = v.definition
  const rate = str(d['rate'])
  switch (v.kind) {
    case 'PERCENT':
      return `${rate}% của ${v.metric}`
    case 'PER_UNIT':
      return `${rate} đ mỗi đơn vị ${v.metric}`
    case 'FIXED':
      return `${rate} đ cố định`
    case 'TIERED':
      return `Lũy tiến ${list(d['tiers']).length} bậc theo ${v.metric}`
    default:
      return `Mốc thưởng ${list(d['tiers']).length} bậc theo ${v.metric}`
  }
}

/** Chuỗi nhập chỉ tiêu -> chuỗi số hợp lệ hoặc null (rỗng = 0). */
export function metricValue(v: string): string | null {
  if (v.trim() === '') return '0'
  return parseDec(v) === null ? null : v.trim()
}
