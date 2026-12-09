import type { ModuleId } from './access'
import type { ActionDef } from './actions'

export type CellFormat = 'text' | 'money' | 'date' | 'datetime' | 'status' | 'expiry'

export interface ColumnDef {
  readonly key: string
  readonly label: string
  readonly format?: CellFormat
}

export interface ListSource {
  readonly id: string
  readonly label: string
  /** Phương thức whitelisted trả `{items}` (ví dụ hàng đợi duyệt). */
  readonly method?: string
  /** Hoặc đọc DocType qua REST; `mine` lọc theo người dùng hiện tại ở trường này. */
  readonly doctype?: string
  readonly mineField?: string
  readonly emptyText: string
}

export interface FormField {
  readonly key: string
  readonly label: string
  readonly type: 'text' | 'decimal' | 'date'
  readonly required?: boolean
  readonly hint?: string
}

export interface LineColumn {
  readonly key: string
  readonly label: string
  readonly kind: 'item' | 'decimal'
  readonly placeholder?: string
}

export interface LinesConfig {
  readonly columns: readonly LineColumn[]
  /** purchase: qty*price*(1-discount); sales: tách thuế theo dòng. */
  readonly mode: 'purchase' | 'sales'
  readonly jsonField: string
  readonly itemDoctype: string
}

export interface CreateConfig {
  /** Hậu tố method sau `vita_erp.modules.<mod>.api.` */
  readonly method: string
  readonly fields: readonly FormField[]
  readonly lines: LinesConfig | null
  readonly taxInclusiveToggle?: boolean
  /** Lỗi theo trường, mirror kiểm tra của backend (server vẫn là nguồn chân lý). */
  readonly validate?: (form: Readonly<Record<string, string>>) => Record<string, string>
  readonly buildArgs: (form: Readonly<Record<string, string>>, lines: readonly Record<string, string>[], taxInclusive: boolean) => Record<string, unknown>
}

export interface DocConfig {
  readonly module: ModuleId
  readonly slug: string
  readonly basePath: string
  readonly title: string
  readonly singular: string
  readonly doctype: string
  readonly sources: readonly ListSource[]
  readonly columns: readonly ColumnDef[]
  readonly statusFilters: readonly string[]
  readonly searchKeys: readonly string[]
  readonly fields: readonly ColumnDef[]
  readonly lines: LinesConfig | null
  readonly create: CreateConfig | null
  readonly actions: readonly ActionDef[]
  /** Chứng từ có phiếu duyệt liên kết (Vita Approval Request theo ref). */
  readonly linkedApproval: boolean
  /** Phiếu duyệt chính là chứng từ (mod_approvals). */
  readonly isApproval?: boolean
  /** Hiện tồn khả dụng / giữ chỗ (bán hàng). */
  readonly showStock?: boolean
  readonly notices?: (ctx: NoticeContext) => string[]
  readonly extraLinks?: readonly { readonly to: string; readonly label: string; readonly perm: string }[]
}

export interface NoticeContext {
  readonly doc: Readonly<Record<string, unknown>> | null
  readonly threshold: string | null
}

export function methodPath(module: string, method: string): string {
  const mod = module.replace('mod_', '')
  return `vita_erp.modules.${mod}.api.${method}`
}
