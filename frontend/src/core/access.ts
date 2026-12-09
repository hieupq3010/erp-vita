/** Logic hiển thị thuần (không phụ thuộc Vue): FE chỉ phản chiếu quyết định của server. */

export const MODULE_IDS = [
  'mod_core',
  'mod_approvals',
  'mod_purchase',
  'mod_sales',
  'mod_contracts',
  'mod_inventory',
  'mod_accounting',
  'mod_retail',
  'mod_hrm',
  'mod_tender_moq',
] as const
export type ModuleId = (typeof MODULE_IDS)[number]

export interface Bootstrap {
  readonly user: string
  /** Trạng thái bật HIỆU LỰC do server tính (đã áp phụ thuộc cứng). */
  readonly modules: Readonly<Record<string, boolean>>
  /** module -> các action được phép (theo ma trận vị trí). */
  readonly permissions: Readonly<Record<string, readonly string[]>>
  /** Vị trí (Designation) hiện tại, để hiển thị. */
  readonly position?: readonly string[]
  /** Tham số cấu hình server công khai cho FE (ví dụ ngưỡng duyệt mua hàng). Không hard-code ở FE. */
  readonly settings?: Readonly<Record<string, string>>
  /** Canary theo người dùng: percent hiệu lực (0..100) và người dùng này có nằm trong canary không. */
  readonly canary?: Canary
  /** Mã yêu cầu của lần gọi bootstrap (để tra log). */
  readonly request_id?: string
}

interface Canary {
  readonly percent: number
  readonly in_canary: boolean
}

export interface NavItem {
  readonly id: string
  readonly label: string
  readonly module: ModuleId
  readonly route: string
  /** Action tối thiểu để thấy mục; mặc định `read`. */
  readonly requires?: string
}

export function isModuleEnabled(b: Bootstrap, module: string): boolean {
  return module === 'mod_core' || b.modules[module] === true
}

export function can(b: Bootstrap, module: string, action: string): boolean {
  if (!isModuleEnabled(b, module)) return false
  return b.permissions[module]?.includes(action) === true
}

export function visibleNav(items: readonly NavItem[], b: Bootstrap): NavItem[] {
  return items.filter((i) => can(b, i.module, i.requires ?? 'read'))
}
