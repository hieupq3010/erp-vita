/** Mock mod_accounting: hoá đơn nháp (tổng theo dòng) và phân bổ thanh toán FIFO. */
import { centsToString, quotationTotals, stringToCents, validateLine, type MoneyLine } from '../money'
import { check, DT, fail, insert, load, s, save, type Args, type Handler } from './db'

const I = 'vita_erp.modules.accounting.api.invoice.'

/** Mirror invoice_service.parse_lines: khoá qty, unit_price, discount_percent, tax_percent. */
function moneyLines(raw: unknown): MoneyLine[] {
  let data: unknown = raw
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw || '[]')
    } catch {
      return fail('ERR_INVALID_LINE', 400, 'invalid lines_json')
    }
  }
  if (!Array.isArray(data)) return fail('ERR_INVALID_LINE', 400, 'lines must be a list')
  return data.map((r, i) => {
    const o = r as Record<string, unknown>
    const line: MoneyLine = { qty: s(o['qty']), unit_price: s(o['unit_price']), discount: s(o['discount_percent']) || '0', tax_rate: s(o['tax_percent']) || '0' }
    const err = validateLine(line)
    if (err !== null) fail('ERR_INVALID_LINE', 400, `dòng ${i + 1}: ${err}`)
    return line
  })
}

function totals(a: Args): { net: string; tax: string; total: string } {
  return quotationTotals(moneyLines(a['lines_json']), Number(a['tax_inclusive'] ?? 0) === 1)
}

export function accountingHandlers(): Record<string, Handler> {
  return {
    [`${I}simulate_invoice`]: (a) => {
      check('mod_accounting', 'read')
      return totals(a)
    },
    [`${I}create_invoice_draft`]: (a) => {
      const user = check('mod_accounting', 'create')
      const t = totals(a)
      const db = load()
      const doc = insert(db, DT.invoice, { customer: s(a['customer']), tax_inclusive: Number(a['tax_inclusive'] ?? 0) === 1 ? 1 : 0, ...t, lines_json: s(a['lines_json']) }, user)
      save(db)
      return { name: doc.name }
    },
    [`${I}simulate_payment`]: (a) => {
      check('mod_accounting', 'read')
      const outstanding = a['outstanding']
      if (!Array.isArray(outstanding)) return fail('ERR_BAD_ARGUMENT', 400, 'outstanding must be a list')
      const pay = stringToCents(s(a['payment']))
      const dues = outstanding.map((r) => ({ inv: s((r as unknown[])[0]), due: stringToCents(s((r as unknown[])[1])) }))
      if (pay === null || pay < 0n || dues.some((d) => d.due === null || d.due < 0n)) return fail('ERR_INVALID_INPUT', 400, 'negative amounts')
      let left = pay
      const allocations: { invoice: string; amount: string }[] = []
      for (const d of dues) {
        if (left <= 0n) break
        const take = left < (d.due as bigint) ? left : (d.due as bigint)
        if (take > 0n) {
          allocations.push({ invoice: d.inv, amount: centsToString(take) })
          left -= take
        }
      }
      return { allocations, unapplied: centsToString(left) }
    },
  }
}
