export interface PoolLine {
  name: string
  participant_type: string
  commitment_status: string
  qty: string
  amount: string
}

export const PARTICIPANT_TYPES: Readonly<Record<string, string>> = { INTERNAL: 'Nội bộ', EXTERNAL_PARTNER: 'Đối tác ngoài' }
export const COMMITMENT_STATUS: Readonly<Record<string, string>> = { PENDING: 'Chưa xác nhận', CONFIRMED: 'Đã xác nhận', DEPOSITED: 'Đã đặt cọc' }

const INT = /^\d+$/

interface PoolTotals {
  readonly qty: bigint
  readonly amount: bigint
  readonly error: string | null
}

/** Tổng số lượng và giá trị cam kết; số không phải số nguyên không âm là lỗi (tiền và số lượng không dùng float). */
export function poolTotals(lines: readonly PoolLine[]): PoolTotals {
  let qty = 0n
  let amount = 0n
  for (const [i, l] of lines.entries()) {
    const q = l.qty.trim() === '' ? '0' : l.qty.trim()
    const a = l.amount.trim() === '' ? '0' : l.amount.trim()
    if (!INT.test(q)) return { qty: 0n, amount: 0n, error: `Dòng ${i + 1}: số lượng phải là số nguyên không âm` }
    if (!INT.test(a)) return { qty: 0n, amount: 0n, error: `Dòng ${i + 1}: giá trị phải là số nguyên đồng không âm` }
    qty += BigInt(q)
    amount += BigInt(a)
  }
  return { qty, amount, error: null }
}

/** Phần trăm tiến độ (0..100, làm tròn xuống) của `value` so với `target`; target <= 0 thì coi như đạt. */
export function progressPercent(value: bigint, target: bigint): number {
  if (target <= 0n) return 100
  const p = (value * 100n) / target
  return Number(p > 100n ? 100n : p)
}

/** Dòng gửi lock_pool (chỉ các khoá backend đọc). */
export function lockLines(lines: readonly PoolLine[]): { participant_type: string; commitment_status: string }[] {
  return lines.map((l) => ({ participant_type: l.participant_type, commitment_status: l.commitment_status }))
}
