import { parseDec } from '../../core/money'

export const STACKING_LABELS: Readonly<Record<string, string>> = {
  COMPOUNDING: 'Nối tiếp theo thứ tự ưu tiên',
  ADDITIVE: 'Cộng dồn phần trăm',
  EXCLUSIVE_BEST_WINS: 'Chỉ lấy mức cao nhất',
}

export const STACKING_NOTES: Readonly<Record<string, string>> = {
  COMPOUNDING: 'Các khuyến mại phần trăm áp nối tiếp theo thứ tự ưu tiên tăng dần (mặc định). Giá cuối không thấp hơn mức trần giảm và không âm.',
  ADDITIVE: 'Các phần trăm được cộng lại rồi giảm một lần trên giá gốc. Giá cuối không thấp hơn mức trần giảm.',
  EXCLUSIVE_BEST_WINS: 'Chỉ áp khuyến mại có phần trăm cao nhất; các khuyến mại còn lại bị bỏ qua.',
}

interface Tier {
  readonly name: string
  readonly min_bags: string
}

/**
 * Bậc tích luỹ lưu ở accumulation_tiers_json, đơn vị "Túi". Hai dạng như backend: danh sách bậc
 * hoặc {items, tiers}. JSON hỏng hoặc bậc sai định dạng thì bỏ qua; kết quả sắp theo ngưỡng tăng dần.
 */
export function parseTiers(text: unknown): Tier[] {
  let data: unknown
  try {
    data = JSON.parse(String(text ?? '[]') || '[]')
  } catch {
    return []
  }
  const list = Array.isArray(data) ? data : (data as { tiers?: unknown } | null)?.tiers
  if (!Array.isArray(list)) return []
  const out: Tier[] = []
  for (const t of list as Record<string, unknown>[]) {
    const min = parseDec(String(t['min_bags'] ?? ''))
    if (typeof t['name'] === 'string' && min !== null && min.n >= 0n) out.push({ name: t['name'], min_bags: String(t['min_bags']) })
  }
  return out.sort((a, b) => Number(a.min_bags) - Number(b.min_bags))
}

/** SKU tham gia chương trình tích luỹ; null = mọi SKU. */
export function tierItems(text: unknown): string[] | null {
  try {
    const data = JSON.parse(String(text ?? '[]') || '[]') as { items?: unknown } | unknown[] | null
    if (Array.isArray(data) || data === null) return null
    return Array.isArray(data.items) && data.items.length > 0 ? data.items.map(String) : null
  } catch {
    return null
  }
}
