/**
 * Phân bổ Largest Remainder trên số nguyên (đồng VND): tổng phần chia == tổng gốc tuyệt đối.
 * Mirror `vita_core.money.largest_remainder` với places = 0; hoà phần dư thì dòng chỉ số nhỏ hơn được trước.
 * Trả null khi đầu vào không hợp lệ (không có trọng số, trọng số âm, tổng trọng số bằng 0).
 */
export function largestRemainder(total: bigint, weights: readonly bigint[]): bigint[] | null {
  if (weights.length === 0 || weights.some((w) => w < 0n)) return null
  const wsum = weights.reduce((a, b) => a + b, 0n)
  if (wsum === 0n) return null
  const sign = total < 0n ? -1n : 1n
  const units = total < 0n ? -total : total
  const base = weights.map((w) => (units * w) / wsum)
  const rem = weights.map((w) => (units * w) % wsum)
  const left = Number(units - base.reduce((a, b) => a + b, 0n))
  const order = weights.map((_, i) => i).sort((i, j) => {
    const ri = rem[i] ?? 0n
    const rj = rem[j] ?? 0n
    return ri === rj ? i - j : ri > rj ? -1 : 1
  })
  for (const i of order.slice(0, left)) base[i] = (base[i] ?? 0n) + 1n
  return base.map((x) => x * sign)
}

interface Participant {
  readonly name: string
  readonly qty: string
}

/** Chi phí chung chia theo số lượng cam kết của từng bên. */
export function allocateSharedCost(totalCost: string, parts: readonly Participant[]): { name: string; qty: string; share: string }[] | string {
  const t = totalCost.trim()
  if (!/^-?\d+$/.test(t)) return 'Chi phí chung phải là số nguyên đồng'
  const weights: bigint[] = []
  for (const p of parts) {
    if (!/^\d+$/.test(p.qty.trim())) return `Số lượng của ${p.name || 'một bên tham gia'} phải là số nguyên không âm`
    weights.push(BigInt(p.qty.trim()))
  }
  const shares = largestRemainder(BigInt(t), weights)
  if (shares === null) return 'Cần ít nhất một bên có số lượng lớn hơn 0'
  return parts.map((p, i) => ({ name: p.name, qty: p.qty.trim(), share: String(shares[i]) }))
}
