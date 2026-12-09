// Chụp ảnh giao diện; API được chặn ở tầng trình duyệt CHỈ khi truyền --fake (khi backend chưa chạy).
import { chromium } from '@playwright/test'
import fs from 'node:fs'

const base = process.env.BASE ?? 'http://127.0.0.1:5201'
const fake = process.argv.includes('--fake')
const out = 'E:/erp-VITA-live/reports/live_visual_proof'
fs.mkdirSync(out, { recursive: true })

const ACTIONS = ['read', 'create', 'write', 'delete', 'submit', 'cancel', 'approve', 'export', 'print', 'lock_unlock']
const MODS = ['mod_approvals', 'mod_purchase', 'mod_sales', 'mod_contracts', 'mod_inventory', 'mod_accounting', 'mod_retail', 'mod_hrm', 'mod_tender_moq', 'mod_crm', 'mod_treasury', 'mod_hrm_comp', 'mod_projects', 'mod_collab', 'mod_core']
const boot = { user: 'hr.manager@vita.local', position: ['Trưởng phòng Nhân sự'], modules: Object.fromEntries(MODS.map((m) => [m, true])), permissions: Object.fromEntries(MODS.map((m) => [m, ACTIONS])) }
const NAMES = ['Nguyễn Văn An', 'Trần Thị Bình', 'Lê Minh Châu', 'Phạm Quốc Dũng', 'Hoàng Thu Hà', 'Vũ Đức Huy', 'Đặng Mai Lan', 'Bùi Anh Khoa', 'Ngô Thanh Mai', 'Đỗ Hải Nam', 'Lý Kim Oanh', 'Phan Gia Phúc']
const DEPT = ['Ban giám đốc', 'Nhân sự', 'Kinh doanh', 'Kho vận', 'Kế toán']
const emps = NAMES.map((n, i) => ({ name: `EMP-${String(i + 1).padStart(3, '0')}`, employee_name: n, designation: i === 0 ? 'Tổng giám đốc' : i < 4 ? 'Trưởng phòng' : 'Nhân viên', department: DEPT[i % 5], reports_to: i === 0 ? '' : i < 4 ? 'EMP-001' : `EMP-00${(i % 3) + 2}`, status: 'Active', company_email: `u${i}@vita.local`, cell_number: `09${i}0 123 45${i}`, date_of_joining: `202${i % 5}-0${(i % 9) + 1}-15`, employment_type: i % 2 ? 'Full-time' : 'Hợp đồng 12 tháng', contract_end_date: i % 3 === 0 ? '2026-12-30' : i % 3 === 1 ? '2027-08-01' : '' }))
const STAT = ['FULL', 'FULL', 'FULL', 'LATE', 'FULL', 'WEEKEND', 'WEEKEND', 'FULL', 'LEAVE', 'FULL', 'FULL', 'BUSINESS_TRIP', 'ABSENT', 'WEEKEND', 'WEEKEND', 'FULL', 'HALF', 'FULL', 'EARLY', 'FULL', 'WEEKEND', 'WEEKEND', 'HOLIDAY', 'FULL', 'FULL', 'MISSING_OUT', 'FULL', 'WEEKEND', 'WEEKEND', 'FULL']
const summary = (e, k) => ({ employee: e.name, standard: '22.00', cong_lam: '16.00', cong_tac: '1.00', cong_le: '1.00', cong_phep: '1.00', tong_cong: String(18 + (k % 4)) + '.00', lan_muon: k % 3, lan_som: k % 2, phut_muon: 12, phut_som: 5, vang: k % 4 === 0 ? 1 : 0, thieu_cham: 1, can_giai_trinh: 1, gio_lam: '150.00', days: STAT.map((s, i) => ({ day: `2026-12-${String(i + 1).padStart(2, '0')}`, status: (k + i) % 11 === 0 && s === 'FULL' ? 'ABSENT' : s, counted: '1.00', cong_phep: '0', gio_lam: '8.00', phut_muon: 0, phut_som: 0, can_giai_trinh: false, outside: false })) })
const ok = (message) => ({ status: 200, contentType: 'application/json', body: JSON.stringify({ message }) })
const data = (d) => ({ status: 200, contentType: 'application/json', body: JSON.stringify({ data: d }) })

const browser = await chromium.launch({ channel: process.env.CH ?? 'msedge' })
async function shot(name, url, w, h, full = false) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } })
  const page = await ctx.newPage()
  if (fake) {
    await page.route('**/api/**', (route) => {
      const u = route.request().url()
      if (u.includes('frappe_api.bootstrap')) return route.fulfill(ok(boot))
      if (u.includes('hrm.my_day')) return route.fulfill(ok({ date: '2026-12-09', status: 'WORKING', cong: '0.50', cong_leave: '0.00', late_min: 0, early_min: 0, hours: '4.20', needs_explanation: false, punches: 1 }))
      if (u.includes('hrm.my_balance')) return route.fulfill(ok({ year: 2026, carryover: '3.00', accrued_ytd: '11.00', approved_used: '5.00', pending_reserved: '1.00', remaining: '8.00' }))
      if (u.includes('timesheet_state')) return route.fulfill(ok({ period: '2026-12', state: 'OPEN' }))
      if (u.includes('timesheet_list')) return route.fulfill(ok(emps.map((e, k) => ({ ...summary(e, k), days: undefined }))))
      if (u.includes('timesheet_month')) { const e = emps.find((x) => u.includes(x.name)) ?? emps[0]; return route.fulfill(ok({ state: 'OPEN', frozen: false, summary: summary(e, emps.indexOf(e)) })) }
      if (u.includes('my_queue')) return route.fulfill(ok({ items: [{ name: 'AP-1', ref_doctype: 'Vita Leave Request', ref_name: 'LV-0007' }, { name: 'AP-2', ref_doctype: 'Purchase Request', ref_name: 'PR-0012' }] }))
      if (u.includes('/api/resource/Employee')) return route.fulfill(data(emps))
      if (u.includes('Vita%20Leave%20Request')) return route.fulfill(data([{ name: 'LV-0007', employee: 'EMP-004', leave_type: 'Phép năm', from_date: '2026-12-20', to_date: '2026-12-24', days: 3, status: 'Pending Approval' }, { name: 'LV-0005', employee: 'EMP-002', leave_type: 'Ốm đau', from_date: '2026-11-02', to_date: '2026-11-03', days: 2, status: 'Approved' }]))
      return route.fulfill(data([]))
    })
  }
  await page.goto(base + url, { waitUntil: 'networkidle' })
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${out}/${name}`, fullPage: full })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
  console.log(name, 'overflowX=', overflow)
  await ctx.close()
}
const extra = process.argv.filter((a) => a.startsWith('--only='))[0]?.slice(7)
const jobs = [
  ['hrm_1440.png', '/vita/hrm/timesheet', 1440, 900],
  ['hrm_390.png', '/vita/hrm/directory', 390, 844],
  ['home_1440.png', '/vita/hrm/my-day', 1440, 900],
  ['hrm_directory_1440.png', '/vita/hrm/directory', 1440, 900],
  ['hrm_leave_1440.png', '/vita/hrm/leave', 1440, 900],
  ['hrm_org_1440.png', '/vita/hrm/org', 1440, 900],
  ['hrm_timesheet_390.png', '/vita/hrm/timesheet', 390, 844],
  ['hrm_timesheet_1280.png', '/vita/hrm/timesheet', 1280, 800],
  ['hrm_timesheet_768.png', '/vita/hrm/timesheet', 768, 1024],
]
for (const j of jobs) if (!extra || j[0].startsWith(extra)) await shot(...j)
await browser.close()
