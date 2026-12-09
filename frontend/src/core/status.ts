export type StatusTone = 'neutral' | 'info' | 'warning' | 'success' | 'danger'

interface StatusInfo {
  readonly label: string
  readonly tone: StatusTone
}

const MAP: Readonly<Record<string, StatusInfo>> = {
  // Purchase / Sales (Select của DocType)
  Draft: { label: 'Nháp', tone: 'neutral' },
  'Pending Approval': { label: 'Chờ duyệt', tone: 'warning' },
  Approved: { label: 'Đã duyệt', tone: 'success' },
  Rejected: { label: 'Bị từ chối', tone: 'danger' },
  Confirmed: { label: 'Đã xác nhận (đơn bán)', tone: 'info' },
  Cancelled: { label: 'Đã huỷ', tone: 'neutral' },
  // Vita Approval Request
  PENDING: { label: 'Đang chờ duyệt', tone: 'warning' },
  PENDING_CEO_T5: { label: 'Chờ CEO (T5)', tone: 'warning' },
  APPROVED: { label: 'Đã duyệt', tone: 'success' },
  REJECTED: { label: 'Bị từ chối', tone: 'danger' },
  // Vita Contract
  Active: { label: 'Đang hiệu lực', tone: 'success' },
  Expired: { label: 'Đã hết hạn', tone: 'danger' },
  Terminated: { label: 'Đã chấm dứt', tone: 'neutral' },
  // Vita Stock Reservation (mock; backend chưa có trường status)
  RESERVED: { label: 'Đang giữ chỗ', tone: 'info' },
  RELEASED: { label: 'Đã giải phóng', tone: 'neutral' },
}

export function statusInfo(status: string): StatusInfo {
  return MAP[status] ?? { label: status, tone: 'neutral' }
}

interface ExpiryBadge {
  readonly label: string
  readonly tone: StatusTone
}

const DAY_MS = 86_400_000

/** Số ngày còn lại tới ngày kết thúc (ngày kết thúc tính trọn ngày). null nếu không có ngày. */
export function daysToExpiry(endDate: string | null | undefined, today: Date): number | null {
  if (!endDate) return null
  const end = Date.UTC(Number(endDate.slice(0, 4)), Number(endDate.slice(5, 7)) - 1, Number(endDate.slice(8, 10)))
  const now = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((end - now) / DAY_MS)
}

const EXPIRY_WARN_DAYS = 30

export function expiryBadge(status: string, endDate: string | null | undefined, today: Date): ExpiryBadge | null {
  if (status === 'Expired') return { label: 'Đã hết hạn', tone: 'danger' }
  if (status !== 'Active') return null
  const d = daysToExpiry(endDate, today)
  if (d === null) return { label: 'Không thời hạn', tone: 'neutral' }
  if (d < 0) return { label: `Quá hạn ${-d} ngày`, tone: 'danger' }
  if (d <= EXPIRY_WARN_DAYS) return { label: d === 0 ? 'Hết hạn hôm nay' : `Sắp hết hạn: còn ${d} ngày`, tone: 'warning' }
  return { label: `Còn ${d} ngày`, tone: 'success' }
}
