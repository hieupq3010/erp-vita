/**
 * Tiền VND dùng số nguyên lớn (BigInt), tuyệt đối không dùng float.
 * Quy tắc khớp backend: làm tròn HALF_UP 2 chữ số sau từng dòng, tổng = tổng các dòng đã làm tròn.
 * Giá trị tiền luôn là chuỗi thập phân (ví dụ "1500000.50") khi vào/ra khỏi hàm.
 */

interface Dec {
  readonly n: bigint
  readonly s: number
}

const DECIMAL_RE = /^-?\d+(\.\d+)?$/

export function parseDec(raw: string | number | null | undefined): Dec | null {
  const text = String(raw ?? '')
  const t = text.trim()
  if (!DECIMAL_RE.test(t)) return null
  const neg = t.startsWith('-')
  const body = neg ? t.slice(1) : t
  const [ip = '0', fp = ''] = body.split('.')
  const n = BigInt(ip + fp)
  return { n: neg ? -n : n, s: fp.length }
}

const pow10 = (k: number): bigint => 10n ** BigInt(k)

/** Chia làm tròn HALF_UP (xa số 0 khi hoà). den > 0. */
function divRound(num: bigint, den: bigint): bigint {
  const neg = num < 0n
  const a = neg ? -num : num
  const q = a / den
  const r = a % den
  const up = r * 2n >= den ? q + 1n : q
  return neg ? -up : up
}

/** Đưa (n / 10^s) về số "xu" (scale 2), HALF_UP. */
function toCents(n: bigint, s: number): bigint {
  if (s <= 2) return n * pow10(2 - s)
  return divRound(n, pow10(s - 2))
}

export function centsToString(c: bigint): string {
  const neg = c < 0n
  const a = neg ? -c : c
  const whole = a / 100n
  const frac = (a % 100n).toString().padStart(2, '0')
  return `${neg ? '-' : ''}${whole.toString()}.${frac}`
}

export function stringToCents(text: string): bigint | null {
  const d = parseDec(text)
  return d === null ? null : toCents(d.n, d.s)
}

export interface MoneyLine {
  readonly qty: string
  readonly unit_price: string
  readonly discount?: string
  readonly tax_rate?: string
}

/** Lỗi hợp lệ của dòng (khớp InvalidLineError của backend); null = hợp lệ. */
export function validateLine(line: MoneyLine): string | null {
  const qty = parseDec(line.qty)
  const price = parseDec(line.unit_price)
  const disc = parseDec(line.discount ?? '0')
  const tax = parseDec(line.tax_rate ?? '0')
  if (qty === null || qty.n <= 0n) return 'Số lượng phải lớn hơn 0'
  if (price === null || price.n < 0n) return 'Đơn giá không được âm'
  if (disc === null || disc.n < 0n || disc.n > 100n * pow10(disc.s)) return 'Chiết khấu từ 0 đến 100%'
  if (tax === null || tax.n < 0n || tax.n > 100n * pow10(tax.s)) return 'Thuế suất từ 0 đến 100%'
  return null
}

/** Thành tiền một dòng (xu) = qty * price * (1 - discount%), HALF_UP. Dòng sai -> 0. */
export function lineCents(line: MoneyLine): bigint {
  if (validateLine(line) !== null) return 0n
  const qty = parseDec(line.qty) as Dec
  const price = parseDec(line.unit_price) as Dec
  const disc = parseDec(line.discount ?? '0') as Dec
  const factor = 100n * pow10(disc.s) - disc.n // (100 - disc) * 10^ds
  const num = qty.n * price.n * factor
  return toCents(num, qty.s + price.s + disc.s + 2)
}

export function sumLineCents(lines: readonly MoneyLine[]): bigint {
  let total = 0n
  for (const l of lines) total += lineCents(l)
  return total
}

export function sumLines(lines: readonly MoneyLine[]): string {
  return centsToString(sumLineCents(lines))
}

interface QuoteTotals {
  readonly net: string
  readonly tax: string
  readonly total: string
}

/**
 * Báo giá và hoá đơn nháp: khớp quotation_totals / document_totals của backend
 * (tách thuế theo từng dòng; chiết khấu % nếu có, mặc định 0).
 */
export function quotationTotals(lines: readonly MoneyLine[], taxInclusive: boolean): QuoteTotals {
  let net = 0n
  let tax = 0n
  for (const l of lines) {
    if (validateLine(l) !== null) continue
    const qty = parseDec(l.qty) as Dec
    const price = parseDec(l.unit_price) as Dec
    const rate = parseDec(l.tax_rate ?? '0') as Dec
    const disc = parseDec(l.discount ?? '0') as Dec
    const amountN = qty.n * price.n * (100n * pow10(disc.s) - disc.n)
    const amountS = qty.s + price.s + disc.s + 2
    const amountCents = toCents(amountN, amountS)
    const hundredR = 100n * pow10(rate.s)
    let lineNet: bigint
    let lineTax: bigint
    if (taxInclusive) {
      // net = amount / (1 + rate/100)
      lineNet = divRound(amountN * hundredR * pow10(2), (hundredR + rate.n) * pow10(amountS))
      lineTax = amountCents - lineNet
    } else {
      lineNet = amountCents
      lineTax = divRound(lineNet * rate.n, hundredR)
    }
    net += lineNet
    tax += lineTax
  }
  return { net: centsToString(net), tax: centsToString(tax), total: centsToString(net + tax) }
}

/** Tổng >= ngưỡng thì cần duyệt (khớp needs_approval). Ngưỡng không hợp lệ -> coi là cần duyệt (an toàn). */
export function needsApproval(total: string, threshold: string): boolean {
  const t = stringToCents(total)
  const th = stringToCents(threshold)
  if (t === null || th === null) return true
  return t >= th
}

/** "1234567.50" -> "1.234.567,50 ₫" (bỏ phần lẻ nếu bằng 0). Dữ liệu sai trả "—". */
export function formatVnd(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const c = stringToCents(value)
  if (c === null) return '—'
  const neg = c < 0n
  const a = neg ? -c : c
  const whole = (a / 100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')
  const frac = a % 100n
  const fracText = frac === 0n ? '' : `,${frac.toString().padStart(2, '0')}`
  return `${neg ? '-' : ''}${whole}${fracText} ₫`
}
