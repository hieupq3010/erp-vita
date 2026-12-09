import type { StatusTone } from '../../core/status'
import type { ColumnId, ItemStatus } from './types'
import type { Frequency, TaskGroup, TaskRole, TaskRow, TaskSort, TaskTab } from './tasksTypes'

export const TABS: readonly { key: TaskTab; label: string }[] = [
  { key: 'mine', label: 'Tôi làm' },
  { key: 'support', label: 'Tôi hỗ trợ' },
  { key: 'assigned', label: 'Tôi giao' },
  { key: 'watch', label: 'Tôi theo dõi' },
  { key: 'all', label: 'Tất cả' },
]

export const GROUPS: readonly { key: TaskGroup; label: string }[] = [
  { key: 'overdue', label: 'Quá hạn' },
  { key: 'today', label: 'Hôm nay' },
  { key: 'tomorrow', label: 'Ngày mai' },
  { key: 'week', label: 'Tuần này' },
  { key: 'later', label: 'Sau đó' },
  { key: 'none', label: 'Chưa có hạn' },
  { key: 'done', label: 'Đã xong' },
]

export const SORTS: readonly { key: TaskSort; label: string }[] = [
  { key: 'due', label: 'Hạn gần nhất' },
  { key: 'created', label: 'Mới tạo' },
  { key: 'title', label: 'Tên A-Z' },
  { key: 'status', label: 'Trạng thái' },
]

export const COLUMNS: readonly { key: ColumnId; label: string }[] = [
  { key: 'mo', label: 'Mở' },
  { key: 'dang_lam', label: 'Đang làm' },
  { key: 'cho_duyet', label: 'Chờ duyệt' },
  { key: 'xong', label: 'Xong' },
]

export const STATUS_LABEL: Readonly<Record<ItemStatus, string>> = {
  Open: 'Mở',
  Working: 'Đang làm',
  'Pending Review': 'Chờ duyệt',
  Completed: 'Hoàn thành',
  Cancelled: 'Đã hủy',
}

export const ROLE_LABEL: Readonly<Record<TaskRole, string>> = {
  assigner: 'Người giao',
  assignee: 'Người làm',
  co_worker: 'Hỗ trợ',
  watcher: 'Theo dõi',
  other: 'Khác',
}

export const WEEKDAYS: readonly string[] = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']
export const FREQUENCIES: readonly { key: Frequency; label: string }[] = [
  { key: 'DAILY', label: 'Hằng ngày' },
  { key: 'WEEKLY', label: 'Hằng tuần' },
  { key: 'MONTHLY', label: 'Hằng tháng' },
]

const MAX_ATTACH_BYTES = 5 * 1024 * 1024
export const MAX_ATTACH_COUNT = 10
const ATTACH_TYPES: readonly string[] = [
  'image/png',
  'image/jpeg',
  'application/pdf',
  'text/plain',
  'application/msword',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'application/vnd.ms-excel',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
]

export function groupTone(g: TaskGroup): StatusTone {
  if (g === 'overdue') return 'danger'
  if (g === 'today') return 'warning'
  if (g === 'tomorrow') return 'info'
  if (g === 'done') return 'success'
  return 'neutral'
}

/** Chỉ người làm/hỗ trợ/giao mới kéo được; thẻ đã hủy hoặc chỉ theo dõi thì không. */
export function canDragTask(t: TaskRow): boolean {
  return t.column !== null && (t.role === 'assigner' || t.role === 'assignee' || t.role === 'co_worker')
}

/** Từ Chờ duyệt về Đang làm là "trả việc": bắt buộc lý do. */
export function needsReason(from: ColumnId | null, to: string): boolean {
  return from === 'cho_duyet' && to === 'dang_lam'
}

export function isColumn(v: string): v is ColumnId {
  return v === 'mo' || v === 'dang_lam' || v === 'cho_duyet' || v === 'xong'
}

/** Tách danh sách email nhập tay (phẩy, chấm phẩy, xuống dòng), bỏ trống và trùng. */
export function parseList(raw: string): string[] {
  const seen: string[] = []
  for (const part of raw.split(/[,;\n]/)) {
    const v = part.trim()
    if (v !== '' && !seen.includes(v)) seen.push(v)
  }
  return seen
}

/** Lỗi đính kèm (null = hợp lệ). Khớp luật của server để báo sớm; server vẫn kiểm lại. */
export function attachmentError(file: { name: string; type: string; size: number }, existing: number): string | null {
  if (existing >= MAX_ATTACH_COUNT) return `Tối đa ${MAX_ATTACH_COUNT} tệp đính kèm mỗi việc.`
  if (!ATTACH_TYPES.includes(file.type)) return `"${file.name}": loại tệp không được hỗ trợ.`
  if (file.size <= 0 || file.size > MAX_ATTACH_BYTES) return `"${file.name}": tệp phải lớn hơn 0 và tối đa 5 MB.`
  return null
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** "2,4" -> ["T3","T5"]; chuỗi rỗng -> []. */
export function weekdayNames(raw: string): string[] {
  return raw
    .split(',')
    .map((x) => Number.parseInt(x, 10))
    .filter((n) => Number.isInteger(n) && n >= 0 && n <= 6)
    .map((n) => WEEKDAYS[n] ?? '')
}

export function recurrenceText(freq: Frequency, weekdays: string, monthDay: number): string {
  if (freq === 'DAILY') return 'Hằng ngày'
  if (freq === 'WEEKLY') return `Hằng tuần: ${weekdayNames(weekdays).join(', ')}`
  return `Hằng tháng: ngày ${monthDay}`
}

export function toggleWeekday(raw: string, day: number): string {
  const set = new Set(raw.split(',').filter((x) => x.trim() !== '').map((x) => Number.parseInt(x, 10)))
  if (set.has(day)) set.delete(day)
  else set.add(day)
  return [...set].sort((a, b) => a - b).join(',')
}

export function sumDigest(d: { overdue: readonly unknown[]; today: readonly unknown[]; tomorrow: readonly unknown[] }): number {
  return d.overdue.length + d.today.length + d.tomorrow.length
}

/** Đọc tệp thành base64 (không kèm tiền tố data:). */
export function readFileB64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onerror = () => reject(new Error('Không đọc được tệp.'))
    r.onload = () => {
      const s = typeof r.result === 'string' ? r.result : ''
      resolve(s.slice(s.indexOf(',') + 1))
    }
    r.readAsDataURL(file)
  })
}

/** Tải tệp base64 về máy qua thẻ <a download>. */
export function downloadB64(name: string, type: string, b64: string): void {
  const bin = atob(b64)
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0))
  const url = URL.createObjectURL(new Blob([bytes], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}
