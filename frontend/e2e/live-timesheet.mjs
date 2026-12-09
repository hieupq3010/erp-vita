import { chromium } from '@playwright/test'
import fs from 'node:fs'
const u = JSON.parse(fs.readFileSync('../.local/dev_users.json', 'utf8')).users.find((x) => x.user.startsWith('Administrator'))
const B = 'http://127.0.0.1:5200'
const b = await chromium.launch({ channel: 'chrome' })
const page = await (await b.newContext({ viewport: { width: 1440, height: 900 } })).newPage()
const errs = []
page.on('pageerror', (e) => errs.push(String(e)))
page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) errs.push(r.status() + ' ' + r.url().slice(-90)) })
await page.request.post(B + '/api/method/login', { form: { usr: u.user, pwd: u.password } })
await page.goto(B + '/vita/hrm/timesheet', { waitUntil: 'networkidle' })
await page.getByRole('button', { name: /Tổng hợp/ }).click()
await page.waitForTimeout(1500)
const dlg = page.getByRole('button', { name: /Xác nhận|Đồng ý|Tổng hợp|OK/ }).last()
if (await page.locator('[role=dialog],.modal,dialog').count()) { await dlg.click().catch(() => {}); await page.waitForTimeout(2000) }
await page.reload({ waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
await page.screenshot({ path: '../reports/live_visual_proof/hrm_1440.png' })
console.log(JSON.stringify(errs), (await page.innerText('tbody tr >> nth=0')).slice(0, 200))
await b.close()
