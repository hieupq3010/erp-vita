// Crawl live: đăng nhập thật qua 127.0.0.1:5200 -> proxy 8000, đi mọi route, ghi lỗi.
import { chromium } from '@playwright/test'
import fs from 'node:fs'
const users = JSON.parse(fs.readFileSync('../.local/dev_users.json', 'utf8')).users
const entries = Array.isArray(users) ? users : Object.entries(users).map(([k, v]) => ({ user: k, ...(typeof v === 'object' ? v : { pwd: v }) }))
const who = process.env.WHO || 'Administrator'
const e = entries.find((x) => (x.user || x.usr || x.name || x.email || '').toString().startsWith(who))
const usr = e.user || e.usr || e.name || e.email
const pwd = e.pwd || e.password
const BASE = process.env.BASE ?? 'http://127.0.0.1:5200'
const out = { errors: [], http: [], routes: [] }
const b = await chromium.launch({ channel: process.env.PW_CHANNEL || 'chrome' })
const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } })
const page = await ctx.newPage()
page.on('console', (m) => { if (m.type() === 'error') out.errors.push({ url: page.url(), msg: m.text().slice(0, 200) }) })
page.on('pageerror', (e) => out.errors.push({ url: page.url(), msg: 'pageerror ' + String(e).slice(0, 200) }))
page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) out.http.push({ page: page.url(), status: r.status(), url: r.url().replace(BASE, '').slice(0, 120) }) })
await page.goto(BASE + '/vita/login')
await page.waitForTimeout(800)
const r = await page.request.post(BASE + '/api/method/login', { form: { usr, pwd } })
out.login = r.status()
await page.goto(BASE + '/vita/')
await page.waitForTimeout(1500)
const routes = await page.evaluate(() => document.querySelector('#app').__vue_app__.config.globalProperties.$router.getRoutes().map((x) => x.path).filter((p) => !p.includes(':') && !p.includes('*')))
for (const p of [...new Set(routes)]) {
  const before = out.errors.length + out.http.length
  try {
    await page.goto(BASE + p, { waitUntil: 'networkidle', timeout: 15000 })
    await page.waitForTimeout(300)
  } catch (err) { out.errors.push({ url: p, msg: 'nav ' + String(err).slice(0, 100) }) }
  const txt = (await page.innerText('body').catch(() => '')).length
  out.routes.push({ p, newErr: out.errors.length + out.http.length - before, textLen: txt })
  if (['/vita/hrm/timesheet', '/vita/hrm/my-day', '/vita/', '/vita/settings'].includes(p)) await page.screenshot({ path: `../reports/live_visual_proof/live_${p.replace(/\W+/g, '_')}_1440.png` })
}
fs.writeFileSync('../reports/live_crawl.json', JSON.stringify(out, null, 1))
console.log(JSON.stringify({ login: out.login, routes: out.routes.length, errors: out.errors.length, http: out.http.length, bad: out.routes.filter((x) => x.newErr || x.textLen < 50).slice(0, 40) }))
await b.close()
