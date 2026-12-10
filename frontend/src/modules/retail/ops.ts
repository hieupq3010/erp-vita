import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'

type Args = Record<string, unknown>
const call = <T>(fn: string, args: Args = {}): Promise<T> => callMethod<T>(methodPath('mod_retail', `retail_ops.${fn}`), args)
const js = (v: unknown): string => JSON.stringify(v)

export interface Row {
  readonly [k: string]: any // eslint-disable-line @typescript-eslint/no-explicit-any -- hàng API đa dạng, mỗi view tự thu hẹp kiểu khi dùng
}

// --- đơn bán lẻ
export const listOrders = (stage = '', search = '', debtOnly = false): Promise<Row[]> => call('list_orders', { stage, search, debt_only: debtOnly ? 1 : 0 })
export const stageCounts = (): Promise<Record<string, number>> => call('order_stage_counts')
export const getOrder = (name: string): Promise<Row> => call('get_order', { name })
export const createOrder = (a: { customer: string; lines: unknown; payment_mode: string; shipping_fee: string; voucher_code: string; partner_ref: string }): Promise<Row> => call('create_order', { ...a, lines: js(a.lines) })
export const simulateOrder = (customer: string, lines: unknown, shippingFee: string, voucherCode: string): Promise<Row> => call('simulate_retail_order', { customer, lines: js(lines), shipping_fee: shippingFee, voucher_code: voucherCode })
export const advanceOrder = (name: string, to: string): Promise<Row> => call('advance_order', { name, to })
export const markOrderPaid = (name: string): Promise<Row> => call('mark_order_paid', { name })
export const confirmDelivery = (name: string, collected: string): Promise<Row> => call('confirm_delivery', { name, collected })
export const returnOrder = (name: string, note: string): Promise<Row> => call('return_order', { name, note })
export const recordDebtPayment = (name: string, amount: string): Promise<Row> => call('record_debt_payment', { name, amount })
export const decideOrderEdit = (name: string, approve: boolean, note: string): Promise<Row> => call('decide_order_edit', { name, approve: approve ? 1 : 0, note })
export const cancelOrder = (name: string, reason: string, note: string, reorder: boolean): Promise<Row> => call('cancel_order', { name, reason, note, reorder: reorder ? 1 : 0 })
export const requestOrderEdit = (name: string, lines: unknown, shippingFee: string, reason: string): Promise<Row> => call('request_order_edit', { name, lines: js(lines), shipping_fee: shippingFee, reason })

// --- CTV / Partner, lô chi
export const listPartners = (status = '', search = ''): Promise<Row[]> => call('list_partners', { status, search })
export const getPartner = (name: string): Promise<Row> => call('get_partner', { name })
export const createPartner = (fullName: string, mobile: string): Promise<Row> => call('create_partner', { full_name: fullName, mobile, partner_type: 'CTV' })
export const partnerAction = (name: string, action: string, reason = ''): Promise<Row> => call('partner_action', { name, action, reason })
export const updatePartner = (name: string, fields: Args): Promise<Row> => call('update_partner', { name, fields: js(fields) })
export const listBatches = (status = ''): Promise<Row[]> => call('list_payout_batches', { status })
export const getBatch = (name: string): Promise<Row> => call('get_payout_batch', { name })
export const createBatch = (batchType: string, periodTo = ''): Promise<Row> => call('create_payout_batch', { batch_type: batchType, period_to: periodTo })
export const batchAction = (name: string, action: string): Promise<Row> => call('payout_batch_action', { name, action })
export const evaluateMonth = (monthEnd: string): Promise<Row[]> => call('evaluate_month', { month_end: monthEnd })

// --- voucher
export const listVouchers = (kind = '', status = '', search = ''): Promise<Row[]> => call('list_vouchers', { kind, status, search })
export const createVoucher = (fields: Args): Promise<Row> => call('create_voucher', { fields: js(fields) })
export const generateVouchers = (fields: Args): Promise<Row> => call('generate_vouchers', { fields: js(fields) })
export const exportVouchers = (tag = ''): Promise<Row[]> => call('export_vouchers', { tag })
export const voucherAction = (name: string, action: string, customer = ''): Promise<Row> => call('voucher_action', { name, action, customer })
export const setBirthday = (customer: string, birthday: string): Promise<Row> => call('set_customer_birthday', { customer, birthday })
export const listBirthdays = (): Promise<Row[]> => call('list_birthdays')
export const issueBirthdayVouchers = (): Promise<Row> => call('issue_birthday_vouchers')

// --- gói định kỳ
export const listSubscriptions = (status = ''): Promise<Row[]> => call('list_subscriptions', { status })
export const createSubscription = (a: Args): Promise<Row> => call('create_subscription', { ...a, items: js(a['items']) })
export const subscriptionAction = (name: string, action: string): Promise<Row> => call('subscription_action', { name, action })
export const runSubscriptions = (): Promise<Row> => call('run_subscriptions')

// --- khuyến mại, bảng giá
export const listPromotions = (phase = '', search = ''): Promise<{ rows: Row[]; counts: Record<string, number> }> => call('list_promotions', { phase, search })
export const getPromotion = (name: string): Promise<Row> => call('get_promotion', { name })
export const savePromotion = (fields: Args, name = ''): Promise<Row> => call('save_promotion', { fields: js(fields), name })
export const promotionAction = (name: string, action: string): Promise<Row> => call('promotion_action', { name, action })
export const previewStack = (price: string, percents: unknown, mode: string, cap: string): Promise<Row> => call('preview_stack', { price, percents: js(percents), mode, cap })
export const listProducts = (search = ''): Promise<Row[]> => call('list_products', { search })
export const savePrice = (item: string, price: string, reason: string): Promise<Row> => call('save_price', { item, price, reason })
export const priceHistory = (item: string): Promise<Row[]> => call('price_history', { item })
