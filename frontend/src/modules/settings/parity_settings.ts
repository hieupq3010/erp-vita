/**
 * Logic thuần của panel bật/tắt module parity. Phản chiếu `vita_core/parity_registry.py`
 * (phụ thuộc cứng, effective_state, validate_toggle, cascade_disable); server vẫn là nguồn chân lý.
 */

export const PARITY_CATEGORIES = [
  'Kinh doanh & Kênh bán',
  'Tài chính & Hóa đơn',
  'Vận hành Kho & Thầu',
  'Nhân sự, Cộng tác & AI',
] as const

export interface ParitySubFeature {
  readonly key: string
  readonly label: string
}

export interface ParityModuleMeta {
  readonly key: string
  readonly label: string
  readonly category: (typeof PARITY_CATEGORIES)[number]
  readonly description: string
  readonly dependsOn: readonly string[]
  readonly subFeatures: readonly ParitySubFeature[]
}

const [KD, TC, VH, NS] = PARITY_CATEGORIES

export const PARITY_META: readonly ParityModuleMeta[] = [
  { key: 'mod_crm', label: 'CRM & Khách hàng 360', category: KD, description: 'Pipeline Lead/Deal, hồ sơ khách hàng 360°.', dependsOn: [], subFeatures: [] },
  {
    key: 'mod_omnichannel',
    label: 'Hộp thư đa kênh',
    category: KD,
    description: 'Unified Inbox: Zalo OA, Facebook, Webchat, Tổng đài.',
    dependsOn: [],
    subFeatures: [
      { key: 'zalo', label: 'Zalo OA' },
      { key: 'facebook', label: 'Facebook Posts/Poll' },
      { key: 'fb_ads', label: 'Facebook Ads' },
      { key: 'webchat', label: 'Webchat' },
      { key: 'telephony', label: 'Tổng đài' },
    ],
  },
  {
    key: 'mod_portal_miniapp',
    label: 'Cổng KB & Mini App',
    category: KD,
    description: 'Cổng tri thức công khai và API Gateway cho Mini App.',
    dependsOn: [],
    subFeatures: [
      { key: 'kb_public', label: 'Cổng tri thức công khai' },
      { key: 'miniapp', label: 'Mini App Gateway' },
    ],
  },
  {
    key: 'mod_treasury',
    label: 'Sổ quỹ & Quỹ tiền kho',
    category: TC,
    description: 'Sổ quỹ tiền mặt/ngân hàng, import sao kê, PayOS.',
    dependsOn: ['mod_accounting'],
    subFeatures: [
      { key: 'payos', label: 'Cổng PayOS' },
      { key: 'cash_import', label: 'Import sao kê/sổ quỹ' },
    ],
  },
  { key: 'mod_einvoice', label: 'Hóa đơn điện tử', category: TC, description: 'Phát hành, điều chỉnh, hủy, tra cứu HĐĐT.', dependsOn: ['mod_accounting'], subFeatures: [] },
  { key: 'mod_accounting_reports', label: 'Báo cáo kế toán mở rộng', category: TC, description: 'Công nợ, doanh thu - chi phí, dòng tiền.', dependsOn: ['mod_accounting'], subFeatures: [] },
  { key: 'mod_inventory_ops', label: 'Quy trình kho chi tiết', category: VH, description: 'Nhập, xuất, điều chuyển, kiểm kê, việc kho.', dependsOn: ['mod_inventory'], subFeatures: [] },
  { key: 'mod_tender_kanban', label: 'Kanban gói thầu', category: VH, description: 'Bảng Kanban điều phối gói thầu.', dependsOn: ['mod_tender_moq'], subFeatures: [] },
  { key: 'mod_hrm_comp', label: 'Bảng công, Chính sách & Lương thưởng', category: NS, description: 'Bảng công tháng, chính sách nội bộ, lương thưởng.', dependsOn: ['mod_hrm'], subFeatures: [] },
  { key: 'mod_projects', label: 'Dự án & Bảng việc', category: NS, description: 'Dự án, bảng việc Kanban/List.', dependsOn: [], subFeatures: [] },
  { key: 'mod_collab', label: 'Chat, Cuộc họp & Lịch', category: NS, description: 'Chat nội bộ, cuộc họp, lịch dùng chung.', dependsOn: [], subFeatures: [] },
  { key: 'mod_ai_copilot', label: 'Trợ lý AI / Copilot', category: NS, description: 'Cổng AI dùng chung: kill-switch, ngân sách, che PII.', dependsOn: [], subFeatures: [] },
]

export const PARITY_KEYS: readonly string[] = PARITY_META.map((m) => m.key)
const BY_KEY: ReadonlyMap<string, ParityModuleMeta> = new Map(PARITY_META.map((m) => [m.key, m]))

export function metaOf(key: string): ParityModuleMeta {
  const m = BY_KEY.get(key)
  if (m === undefined) throw new Error(`unknown parity module ${key}`)
  return m
}

export type Flags = Readonly<Record<string, boolean>>

/** Bật hiệu lực = được yêu cầu bật VÀ mọi phụ thuộc cứng bật hiệu lực (lõi hoặc parity khai báo trước). Mặc định tắt. */
export function effectiveState(requested: Flags, coreEffective: Flags): Record<string, boolean> {
  const state: Record<string, boolean> = {}
  const on = (key: string): boolean => (key in state ? state[key] === true : coreEffective[key] === true)
  for (const m of PARITY_META) state[m.key] = requested[m.key] === true && m.dependsOn.every(on)
  return state
}

/** Phụ thuộc đang tắt (hiệu lực) của module. */
export function missingDeps(requested: Flags, coreEffective: Flags, module: string): string[] {
  const eff = effectiveState(requested, coreEffective)
  return metaOf(module)
    .dependsOn.filter((d) => (d in eff ? eff[d] !== true : coreEffective[d] !== true))
    .sort()
}

/** Module parity đang bật hiệu lực mà phụ thuộc trực tiếp vào `module`. */
export function activeDependents(requested: Flags, coreEffective: Flags, module: string): string[] {
  const eff = effectiveState(requested, coreEffective)
  return PARITY_META.filter((m) => m.dependsOn.includes(module) && eff[m.key] === true)
    .map((m) => m.key)
    .sort()
}

export type ToggleCheck =
  | { readonly ok: true }
  | { readonly ok: false; readonly kind: 'missing_deps' | 'has_dependents'; readonly modules: readonly string[] }

/** Bật: mọi dependency phải bật. Tắt: không còn module phụ thuộc đang bật. */
export function validateToggle(requested: Flags, coreEffective: Flags, module: string, enable: boolean): ToggleCheck {
  metaOf(module)
  if (enable) {
    const modules = missingDeps(requested, coreEffective, module)
    return modules.length > 0 ? { ok: false, kind: 'missing_deps', modules } : { ok: true }
  }
  const modules = activeDependents(requested, coreEffective, module)
  return modules.length > 0 ? { ok: false, kind: 'has_dependents', modules } : { ok: true }
}

/** Tắt `module` và mọi module parity phụ thuộc bắc cầu. */
export function cascadeDisable(requested: Flags, module: string): Record<string, boolean> {
  metaOf(module)
  const out: Record<string, boolean> = { ...requested }
  out[module] = false
  let changed = true
  while (changed) {
    changed = false
    for (const m of PARITY_META) {
      if (out[m.key] === true && m.dependsOn.some((d) => BY_KEY.has(d) && out[d] === false)) {
        out[m.key] = false
        changed = true
      }
    }
  }
  return out
}

export function modulesByCategory(): ReadonlyArray<{ readonly category: string; readonly modules: readonly ParityModuleMeta[] }> {
  return PARITY_CATEGORIES.map((category) => ({ category, modules: PARITY_META.filter((m) => m.category === category) }))
}

/** Trạng thái parity + cấu hình do server trả cho panel. */
export interface ParitySettingsState {
  readonly requested: Flags
  readonly core_effective: Flags
  readonly sub_features: Readonly<Record<string, Flags>>
}
