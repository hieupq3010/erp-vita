/** Lỗi API chuẩn hoá. `code` là mã Vita (ERR_*) nếu server trả; 403 luôn đi cùng màn hình "không có quyền". */
export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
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
