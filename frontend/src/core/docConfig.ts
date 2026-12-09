import type { ModuleId } from './access'
import type { ActionDef } from './actions'

export type CellFormat = 'text' | 'money' | 'date' | 'datetime' | 'status' | 'expiry' | 'dateExpiry' | 'cocq' | 'bool' | 'number'

export interface ColumnDef {
  readonly key: string
  readonly label: string
  readonly format?: CellFormat
  /** Nhãn tiếng Việt cho giá trị liệt kê (Select) của DocType. */
  readonly labels?: Readonly<Record<string, string>>
}

type Row = Readonly<Record<string, unknown>>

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
  readonly type: 'text' | 'decimal' | 'date' | 'select' | 'check'
  readonly required?: boolean
  readonly hint?: string
  /** Lựa chọn cố định cho `select`. */
  readonly options?: readonly { readonly value: string; readonly label: string }[]
  /** Lựa chọn đọc từ một DocType qua REST (ví dụ chọn gói thầu). */
  readonly optionsFrom?: { readonly doctype: string; readonly value: string; readonly label: string }
}

export interface LineColumn {
  readonly key: string
  readonly label: string
  readonly kind: 'item' | 'decimal'
  readonly placeholder?: string
}

export interface LinesConfig {
  readonly columns: readonly LineColumn[]
  /** purchase: qty*price*(1-discount); sales: tách thuế theo dòng (kèm chiết khấu nếu có). */
  readonly mode: 'purchase' | 'sales'
  readonly jsonField: string
  readonly itemDoctype: string
  /** Chuyển dòng do server lưu về khoá hiển thị của cột (ví dụ discount_percent -> discount). */
  readonly fromServer?: (row: Record<string, string>) => Record<string, string>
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
  /** Nút "Xem trước" gọi phương thức simulate (không ghi DB) và hiện kết quả do server tính. */
  readonly simulate?: {
    readonly method: string
    readonly buildArgs?: CreateConfig['buildArgs']
    readonly format: (result: Readonly<Record<string, unknown>>) => string[]
  }
  /** Chữ nút lưu; mặc định "Lưu nháp". */
  readonly submitLabel?: string
}

/** Bảng phụ trong chi tiết chứng từ (ví dụ các bậc tích luỹ của khuyến mại). */
export interface DetailTable {
  readonly id: string
  readonly label: string
  readonly columns: readonly ColumnDef[]
  readonly rows: (doc: Row) => Row[]
  readonly emptyText: string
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
  /** false: DocType không thuộc sổ ghi chú/đã xem của Vita (vd. Batch của ERPNext) nên không hiện luồng ghi chú. */
  readonly notes?: boolean
  /** Mở chi tiết trong ngăn trượt bên phải ngay trên danh sách (chuẩn Base); Ctrl/Cmd+click vẫn mở trang đầy đủ. */
  readonly peek?: boolean
  /** Hiện tồn khả dụng / giữ chỗ (bán hàng). */
  readonly showStock?: boolean
  /** Trường dùng làm tiêu đề trang chi tiết (mặc định title, customer rồi name). */
  readonly titleKey?: string
  /** Thêm trường dẫn xuất (ví dụ trạng thái lô) cho mỗi dòng danh sách và chứng từ chi tiết. */
  readonly derive?: (row: Row) => Record<string, unknown>
  readonly tables?: readonly DetailTable[]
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
