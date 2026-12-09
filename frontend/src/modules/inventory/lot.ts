import { daysToExpiry, LOT_WARN_DAYS } from '../../core/status'

type LotRow = Readonly<Record<string, unknown>>

/**
 * Trạng thái xuất kho của lô, dẫn xuất từ hạn dùng và hồ sơ CO/CQ (cờ custom_compliance_ready do server tính:
 * CO, CQ VERIFIED và có số đăng ký). Ưu tiên: hết hạn > thiếu hồ sơ > cận date > đủ điều kiện.
 */
export function lotStatus(row: LotRow, today: Date): 'LOT_EXPIRED' | 'LOT_NOT_READY' | 'LOT_NEAR_EXPIRY' | 'LOT_READY' {
  const days = daysToExpiry(row['expiry_date'] as string | null | undefined, today)
  if (days !== null && days <= 0) return 'LOT_EXPIRED'
  const ready = row['custom_compliance_ready'] === 1 || row['custom_compliance_ready'] === true || row['custom_compliance_ready'] === '1'
  if (!ready) return 'LOT_NOT_READY'
  if (days !== null && days <= LOT_WARN_DAYS) return 'LOT_NEAR_EXPIRY'
  return 'LOT_READY'
}
