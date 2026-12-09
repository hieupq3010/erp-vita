/** Chi phí AI có tới 6 chữ số thập phân: so sánh bằng BigInt (micro đơn vị), không dùng float. */
const MICRO = 6
const RE = /^\d+(\.\d{1,6})?$/

export function toMicro(text: string): bigint | null {
  const t = text.trim()
  if (!RE.test(t)) return null
  const [ip = '0', fp = ''] = t.split('.')
  return BigInt(ip + fp.padEnd(MICRO, '0'))
}

export function isOverBudget(spent: string, cap: string): boolean {
  const s = toMicro(spent)
  const c = toMicro(cap)
  if (s === null || c === null) return true // dữ liệu hỏng: coi như vượt (fail-closed)
  return s >= c
}

/** Phần trăm đã dùng, làm tròn xuống, kẹp 0..100. Trần 0 -> 100. */
export function budgetUsedPercent(spent: string, cap: string): number {
  const s = toMicro(spent)
  const c = toMicro(cap)
  if (s === null || c === null || c === 0n) return 100
  const pct = Number((s * 100n) / c)
  return Math.min(100, Math.max(0, pct))
}

const ACTION_LABEL: Record<string, string> = {
  ask_phone: 'Xin số điện thoại',
  send_order_link: 'Gửi link đặt hàng',
  create_order: 'Tạo đơn',
  send_payment_link: 'Gửi link thanh toán',
  call: 'Gọi điện',
  handover_manager: 'Chuyển quản lý',
}

/** Chỉ hiển thị hành động đã biết; hành động lạ bị bỏ. */
export function knownActions(actions: readonly string[]): { kind: string; label: string }[] {
  return actions.flatMap((k) => {
    const label = ACTION_LABEL[k]
    return label === undefined ? [] : [{ kind: k, label }]
  })
}
