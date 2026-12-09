import { parseDec } from '../../core/money'

interface OrderRow {
  readonly item: string
  readonly qty_tui: string
}

/** Dòng đơn gửi simulate_order: mặt hàng bắt buộc, số Túi là số thập phân dương (chuỗi, không float). */
export function orderLines(rows: readonly OrderRow[]): { lines: { item: string; qty_tui: string }[]; error: string | null } {
  if (rows.length === 0) return { lines: [], error: 'Cần ít nhất một dòng hàng' }
  const lines: { item: string; qty_tui: string }[] = []
  for (const [i, r] of rows.entries()) {
    const item = r.item.trim()
    const qty = parseDec(r.qty_tui)
    if (item === '') return { lines: [], error: `Dòng ${i + 1}: chọn mặt hàng` }
    if (qty === null || qty.n <= 0n) return { lines: [], error: `Dòng ${i + 1}: số Túi phải lớn hơn 0` }
    lines.push({ item, qty_tui: r.qty_tui.trim() })
  }
  return { lines, error: null }
}

interface PricedLine {
  readonly capped?: boolean
  readonly floored?: boolean
  readonly promotions?: readonly string[]
}

/** Chú thích kết quả tính giá của một dòng (trần giảm, sàn giá vốn). */
export function priceFlags(line: PricedLine): string[] {
  const out: string[] = []
  if (line.capped === true) out.push('Chạm trần giảm giá')
  if (line.floored === true) out.push('Giữ ở giá vốn (cần quyền override_price để bán thấp hơn)')
  return out
}
