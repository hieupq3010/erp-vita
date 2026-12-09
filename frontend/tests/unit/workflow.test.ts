import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { MODULE_IDS, type Bootstrap } from '../../src/core/access'
import {
  allowedActions,
  pendingLevelText,
  t5ReminderText,
  validateDelegation,
  type ActionDef,
} from '../../src/core/actions'
import { APPROVAL_ACTIONS, approvalFlags, parseAudit, parseFlow } from '../../src/core/approval'
import { extractCode, ApiError, isForbidden } from '../../src/core/apiError'
import { formatCell, formatDate, toCsv } from '../../src/core/format'
import { ERR_MODULE_DISABLED, ERR_PERMISSION_DENIED, forbiddenLocation, forbiddenText, guardRoute } from '../../src/core/guard'
import { amountOfRow, errorOfRow, linesError, parseLinesJson, summaryRows } from '../../src/core/lineHelpers'
import { daysToExpiry, expiryBadge, statusInfo } from '../../src/core/status'
import { methodPath } from '../../src/core/docConfig'

const boot = (modules: Record<string, boolean>, perms: Record<string, string[]>): Bootstrap => ({ user: 'u', modules, permissions: perms })

const SUBMIT: ActionDef = { id: 'submit', label: 'Gửi', perm: 'submit', statuses: ['Draft'] }
const CANCEL: ActionDef = { id: 'cancel', label: 'Huỷ', perm: 'cancel', statuses: ['Approved', 'Confirmed'], tone: 'danger' }

describe('allowedActions', () => {
  const b = boot({ mod_sales: true }, { mod_sales: ['read', 'submit'] })
  it('hiện theo quyền và trạng thái', () => {
    expect(allowedActions([SUBMIT, CANCEL], b, 'mod_sales', 'Draft').map((a) => a.id)).toEqual(['submit'])
    expect(allowedActions([SUBMIT, CANCEL], b, 'mod_sales', 'Approved')).toEqual([])
  })
  it('module tắt hoặc chưa có bootstrap: không nút nào', () => {
    expect(allowedActions([SUBMIT], boot({ mod_sales: false }, { mod_sales: ['submit'] }), 'mod_sales', 'Draft')).toEqual([])
    expect(allowedActions([SUBMIT], null, 'mod_sales', 'Draft')).toEqual([])
  })
  it('cờ server false/thiếu thì ẩn', () => {
    const adm = boot({ mod_approvals: true }, { mod_approvals: ['approve'] })
    expect(allowedActions(APPROVAL_ACTIONS, adm, 'mod_purchase', 'PENDING', {})).toEqual([])
    expect(allowedActions(APPROVAL_ACTIONS, adm, 'mod_purchase', 'PENDING', { can_act: true }).map((a) => a.id)).toEqual(['approve', 'reject'])
  })
  it('property: không bao giờ hiện nút khi thiếu quyền', () => {
    fc.assert(
      fc.property(fc.subarray(['read', 'submit', 'cancel', 'approve']), fc.constantFrom('Draft', 'Approved', 'Confirmed', 'PENDING'), (perms, st) => {
        const bb = boot({ mod_sales: true, mod_approvals: true }, { mod_sales: perms, mod_approvals: perms })
        return allowedActions([SUBMIT, CANCEL, ...APPROVAL_ACTIONS], bb, 'mod_sales', st, { can_act: true }).every((a) => perms.includes(a.perm))
      }),
    )
  })
})

describe('approval', () => {
  const flow = JSON.stringify({
    requester: 'a',
    current: 1,
    status: 'PENDING',
    levels: [{ approvers: ['b', 'a'] }, { approvers: ['c', 'a'] }],
    approvals: [['b'], []],
  })
  it('người tạo không bao giờ được duyệt; người đã duyệt cấp trước không duyệt lại', () => {
    const f = parseFlow(flow)
    expect(approvalFlags(f, 'PENDING_CEO_T5', 'a')).toEqual({ can_act: false, is_requester: true })
    expect(approvalFlags(f, 'PENDING_CEO_T5', 'c').can_act).toBe(true)
    expect(approvalFlags(f, 'PENDING_CEO_T5', 'b').can_act).toBe(false)
    expect(approvalFlags(f, 'APPROVED', 'c').can_act).toBe(false)
    expect(approvalFlags(null, 'PENDING', 'c').can_act).toBe(false)
  })
  it('parse an toàn dữ liệu hỏng', () => {
    expect(parseFlow('{oops')).toBeNull()
    expect(parseAudit('nope')).toEqual([])
  })
  it('chữ cấp duyệt và nhắc T5 (chỉ nhắc, không tự duyệt)', () => {
    expect(pendingLevelText({ status: 'PENDING_CEO_T5', currentLevel: 1, totalLevels: 2 })).toContain('CEO (T5)')
    expect(pendingLevelText({ status: 'PENDING', currentLevel: 0, totalLevels: 2 })).toContain('1/2')
    expect(t5ReminderText('PENDING', null, new Date())).toBeNull()
    expect(t5ReminderText('PENDING_CEO_T5', '2020-01-01 00:00:00', new Date())).toContain('không tự duyệt')
    expect(t5ReminderText('PENDING_CEO_T5', '2999-01-01 00:00:00', new Date())).toContain('Chờ CEO')
  })
  it('ủy quyền: delegate khác người tạo, khoảng thời gian hợp lệ', () => {
    const ok = { requester: 'a', delegate: 'b', validFrom: '2026-01-01T08:00', validTo: '2026-01-02T08:00' }
    expect(validateDelegation(ok)).toEqual({})
    expect(validateDelegation({ ...ok, delegate: 'a' })['delegate']).toBeDefined()
    expect(validateDelegation({ ...ok, delegate: ' ' })['delegate']).toBeDefined()
    expect(validateDelegation({ ...ok, validTo: ok.validFrom })['validTo']).toBeDefined()
    expect(validateDelegation({ ...ok, validFrom: '' })['validFrom']).toBeDefined()
  })
})

describe('guard route', () => {
  const b = boot({ mod_sales: true, mod_purchase: false }, { mod_sales: ['read'], mod_purchase: ['read'] })
  it('module tắt -> ERR_MODULE_DISABLED, thiếu quyền -> ERR_PERMISSION_DENIED', () => {
    expect(guardRoute(b, 'mod_purchase', 'read')).toEqual({ ok: false, code: ERR_MODULE_DISABLED })
    expect(guardRoute(b, 'mod_sales', 'create')).toEqual({ ok: false, code: ERR_PERMISSION_DENIED })
    expect(guardRoute(b, 'mod_sales', 'read')).toEqual({ ok: true })
    expect(guardRoute(null, 'mod_sales', 'read')).toEqual({ ok: false, code: ERR_PERMISSION_DENIED })
  })
  it('property: guard cho qua <=> module bật và có quyền', () => {
    fc.assert(
      fc.property(fc.constantFrom(...MODULE_IDS), fc.boolean(), fc.boolean(), (m, on, has) => {
        const bb = boot({ [m]: on }, { [m]: has ? ['read'] : [] })
        const r = guardRoute(bb, m, 'read')
        return r.ok === ((m === 'mod_core' || on) && has)
      }),
    )
  })
  it('điều hướng và chữ hiển thị', () => {
    expect(forbiddenLocation(ERR_MODULE_DISABLED, '/vita/sales')).toEqual({ path: '/vita/forbidden', query: { code: ERR_MODULE_DISABLED, from: '/vita/sales' } })
    expect(forbiddenText(ERR_MODULE_DISABLED)).toContain('tắt')
    expect(forbiddenText('')).toContain('quyền')
  })
  it('lỗi API 403 map về giao diện forbidden', () => {
    expect(isForbidden(new ApiError(403, 'ERR_MODULE_DISABLED', 'x'))).toBe(true)
    expect(isForbidden(new ApiError(500, 'ERR_PERMISSION_DENIED', 'x'))).toBe(true)
    expect(isForbidden(new ApiError(409, 'ERR_APPROVAL', 'x'))).toBe(false)
    expect(isForbidden(new Error('x'))).toBe(false)
    expect(extractCode('frappe.exceptions.PermissionError: ERR_MODULE_DISABLED', 403)).toBe('ERR_MODULE_DISABLED')
    expect(extractCode('boom', 403)).toBe('ERR_PERMISSION_DENIED')
    expect(extractCode('boom', 500)).toBe('ERR_UNKNOWN')
  })
})

describe('status, hạn hợp đồng, định dạng', () => {
  it('map trạng thái', () => {
    expect(statusInfo('PENDING_CEO_T5').tone).toBe('warning')
    expect(statusInfo('RELEASED').label).toContain('giải phóng')
    expect(statusInfo('Lạ')).toEqual({ label: 'Lạ', tone: 'neutral' })
  })
  it('hạn hợp đồng', () => {
    const today = new Date(2026, 11, 9)
    expect(daysToExpiry('2026-12-10', today)).toBe(1)
    expect(daysToExpiry('2026-12-08', today)).toBe(-1)
    expect(daysToExpiry(null, today)).toBeNull()
    expect(expiryBadge('Active', '2026-12-20', today)?.tone).toBe('warning')
    expect(expiryBadge('Active', '2027-12-20', today)?.tone).toBe('success')
    expect(expiryBadge('Active', '2026-12-01', today)?.tone).toBe('danger')
    expect(expiryBadge('Active', null, today)?.label).toBe('Không thời hạn')
    expect(expiryBadge('Expired', '2026-12-01', today)?.label).toBe('Đã hết hạn')
    expect(expiryBadge('Draft', '2026-12-20', today)).toBeNull()
  })
  it('định dạng ngày, tiền, CSV', () => {
    expect(formatDate('2026-12-09')).toBe('09/12/2026')
    expect(formatDate('2026-12-09 10:30:00', true)).toBe('09/12/2026 10:30')
    expect(formatDate(null)).toBe('—')
    expect(formatCell('1500000.00', 'money')).toBe('1.500.000 ₫')
    expect(formatCell('', 'text')).toBe('—')
    expect(toCsv([{ a: 'x,y', b: 'q"r' }], [{ key: 'a', label: 'A' }, { key: 'b', label: 'B' }])).toBe('A,B\r\n"x,y","q""r"')
  })
  it('đường dẫn method khớp backend', () => {
    expect(methodPath('mod_sales', 'sales_api.create_quotation')).toBe('vita_erp.modules.sales.api.sales_api.create_quotation')
    expect(methodPath('mod_approvals', 'endpoints.approve')).toBe('vita_erp.modules.approvals.api.endpoints.approve')
  })
})

describe('lineHelpers', () => {
  it('thành tiền, lỗi dòng, tổng', () => {
    const rows = [{ qty: '2', unit_price: '1500000', discount: '' }, { qty: '1', unit_price: '250000.50', discount: '10' }]
    expect(amountOfRow(rows[0] as Record<string, string>)).toBe('3000000.00')
    expect(summaryRows('purchase', rows, false)).toEqual([{ key: 'total', label: 'Tổng cộng', value: '3225000.45' }])
    expect(errorOfRow({ qty: '0', unit_price: '1' })).not.toBeNull()
    expect(linesError([])).toContain('ít nhất')
    expect(linesError([{ qty: '1', unit_price: 'x' }])).toContain('Dòng 1')
    expect(linesError(rows)).toBeNull()
  })
  it('báo giá có thuế', () => {
    const s = summaryRows('sales', [{ qty: '1', unit_price: '100000', tax_rate: '10' }], false)
    expect(s.map((x) => x.value)).toEqual(['100000.00', '10000.00', '110000.00'])
  })
  it('parse lines_json an toàn', () => {
    expect(parseLinesJson('[{"qty":"1"}]')).toEqual([{ qty: '1' }])
    expect(parseLinesJson('oops')).toEqual([])
    expect(parseLinesJson('{}')).toEqual([])
  })
})
