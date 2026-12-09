/** Lỗi API chuẩn hoá. `code` là mã Vita (ERR_*) nếu server trả; 403 luôn đi cùng màn hình "không có quyền". */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  /** X-Request-ID do server trả (để tra log); rỗng nếu server không gửi. */
  readonly requestId: string

  constructor(status: number, code: string, message: string, requestId = '') {
    super(message)
    this.requestId = requestId
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

const CODE_RE = /ERR_[A-Z_]+/

/** Tách mã ERR_* từ thân lỗi Frappe (exception / _server_messages) hoặc từ chính thông điệp. */
export function extractCode(raw: string, status: number): string {
  const m = CODE_RE.exec(raw)
  if (m) return m[0]
  return status === 403 ? 'ERR_PERMISSION_DENIED' : status === 409 ? 'ERR_CONFLICT' : 'ERR_UNKNOWN'
}

export function isForbidden(e: unknown): e is ApiError {
  return e instanceof ApiError && (e.status === 403 || e.code === 'ERR_MODULE_DISABLED' || e.code === 'ERR_PERMISSION_DENIED')
}

/** Thông điệp hiển thị cho người dùng: kèm mã yêu cầu của server khi có, để IT tra log. */
export function describeError(e: unknown, fallback: string): string {
  if (!(e instanceof ApiError)) return fallback
  const rid = e.requestId ? ` (mã yêu cầu ${e.requestId})` : ''
  return `${e.code}: ${e.message}${rid}`
}
