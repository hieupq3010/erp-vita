/**
 * Logic thuần của panel Tích hợp ngoài. Server (`vita_core/integration_api.py`) là nguồn chân lý;
 * tại đây chỉ dịch trạng thái ra nhãn tiếng Việt và quyết định tông màu, không bao giờ "bịa" OK.
 */

export type IntegrationMode = 'SANDBOX' | 'PRODUCTION'

export interface IntegrationField {
  readonly key: string
  readonly label: string
  readonly secret: boolean
  readonly required: boolean
  readonly present: boolean
}

export interface IntegrationReport {
  readonly provider: string
  readonly mode: IntegrationMode
  readonly status: string
  readonly ok: boolean
  readonly reason: string
  readonly latency_ms: number | null
  readonly missing: readonly string[]
  readonly correlation_id: string
  readonly checked_at?: string
}

export interface IntegrationProvider {
  readonly id: string
  readonly label: string
  readonly doc: string
  readonly mode: IntegrationMode
  readonly configured: boolean
  readonly missing: readonly string[]
  readonly fields: readonly IntegrationField[]
  readonly modules: readonly { readonly id: string; readonly enabled: boolean }[]
  readonly last_test: IntegrationReport | null
}

export interface IntegrationsState {
  readonly mode: IntegrationMode
  readonly mode_source: string
  readonly providers: readonly IntegrationProvider[]
}

type Tone = 'ok' | 'warn' | 'error' | 'idle'

const STATUS_LABEL: Readonly<Record<string, string>> = {
  OK: 'Kết nối được',
  NOT_CONFIGURED: 'Chưa cấu hình',
  MODULE_DISABLED: 'Module đang tắt',
  AUTH_FAILED: 'Khoá bị từ chối',
  UNREACHABLE: 'Không kết nối được',
  RATE_LIMITED: 'Bị giới hạn tần suất',
  ERROR: 'Lỗi từ nhà cung cấp',
}

export function statusLabel(status: string | null | undefined): string {
  if (!status) return 'Chưa kiểm tra'
  return STATUS_LABEL[status] ?? 'Lỗi không xác định'
}

export function statusTone(status: string | null | undefined): Tone {
  if (!status) return 'idle'
  if (status === 'OK') return 'ok'
  if (status === 'NOT_CONFIGURED' || status === 'MODULE_DISABLED' || status === 'RATE_LIMITED') return 'warn'
  return 'error'
}

export function modeLabel(mode: IntegrationMode): string {
  return mode === 'PRODUCTION' ? 'Production (dữ liệu thật)' : 'Sandbox (thử nghiệm)'
}

/** Chỉ đổi sang PRODUCTION mới cần xác nhận; về SANDBOX là hướng an toàn. */
export function needsModeConfirm(current: IntegrationMode, next: IntegrationMode): boolean {
  return current !== next && next === 'PRODUCTION'
}

/** Số khoá bắt buộc đã có và tổng, để hiện "1/2 khoá". */
export function keyProgress(p: IntegrationProvider): { readonly present: number; readonly total: number } {
  const req = p.fields.filter((f) => f.required)
  return { present: req.filter((f) => f.present).length, total: req.length }
}

export function isModuleOff(p: IntegrationProvider): boolean {
  return p.modules.length > 0 && p.modules.every((m) => !m.enabled)
}

/** Khoá nút kiểm tra của đúng tích hợp đang chạy; thiếu khoá KHÔNG khoá nút (server trả lý do thật). */
export function canTest(busyId: string | null, id: string): boolean {
  return busyId === null || busyId !== id
}

export function latencyText(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || ms < 0) return ''
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`
}
