import { centsToString, lineCents, quotationTotals, sumLines, validateLine, type MoneyLine } from './money'

export type Row = Record<string, string>
type LineMode = 'purchase' | 'sales'

function asMoney(row: Row): MoneyLine {
  return { qty: row['qty'] ?? '', unit_price: row['unit_price'] ?? '', discount: row['discount'] || '0', tax_rate: row['tax_rate'] || '0' }
}

/** Thành tiền một dòng (chưa thuế), chuỗi thập phân 2 chữ số. */
export function amountOfRow(row: Row): string {
  return centsToString(lineCents(asMoney(row)))
}

export function errorOfRow(row: Row): string | null {
  return validateLine(asMoney(row))
}

interface SummaryRow {
  readonly key: string
  readonly label: string
  readonly value: string
}

/** Các dòng tổng cuối bảng: mua hàng = tổng dòng; bán hàng = net/thuế/tổng (khớp server). */
export function summaryRows(mode: LineMode, rows: readonly Row[], taxInclusive: boolean): SummaryRow[] {
  if (mode === 'purchase') return [{ key: 'total', label: 'Tổng cộng', value: sumLines(rows.map(asMoney)) }]
  const t = quotationTotals(rows.map(asMoney), taxInclusive)
  return [
    { key: 'net', label: 'Tiền hàng (chưa thuế)', value: t.net },
    { key: 'tax', label: 'Thuế', value: t.tax },
    { key: 'total', label: 'Tổng cộng', value: t.total },
  ]
}

export function parseLinesJson(text: unknown): Row[] {
  try {
    const d = JSON.parse(String(text ?? '[]')) as unknown
    if (!Array.isArray(d)) return []
    return d.map((r) => {
      const o: Row = {}
      for (const [k, v] of Object.entries(r as Record<string, unknown>)) o[k] = String(v ?? '')
      return o
    })
  } catch {
    return []
  }
}

/** Lỗi chung của danh sách dòng (ít nhất một dòng, mọi dòng hợp lệ); null nếu ổn. */
export function linesError(rows: readonly Row[]): string | null {
  if (rows.length === 0) return 'Cần ít nhất một dòng hàng'
  for (let i = 0; i < rows.length; i++) {
    const e = errorOfRow(rows[i] as Row)
    if (e !== null) return `Dòng ${i + 1}: ${e}`
  }
  return null
}
