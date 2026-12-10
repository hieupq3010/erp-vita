// Web Push trên dev-live thật (API + Vite): Cài đặt cá nhân bật/tắt, service worker thật, server gửi pywebpush thật.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-push
// Dev-live đọc khoá VAPID từ .local/vapid_dev.env (scripts/generate_vapid_keys.py --write-dev) và bật cờ endpoint loopback.
// Thư mục dữ liệu dev-live khác mặc định: VITA_DEV_LIVE_DIR (để đọc đúng dev_users.json).
//
// Giới hạn đã biết (ghi thẳng trong báo cáo): Playwright chạy context ẩn danh, Chrome không hỗ trợ Push API ở đó (và
// headless thường không tới được FCM), nên test 1 thử đăng ký THẬT
// và chấp nhận AbortError có thông báo rõ ràng; test 2 thay `PushManager.subscribe` (tầng trình duyệt) bằng đăng ký có
// endpoint là receiver cục bộ để chứng minh trọn chuỗi: UI -> API -> pywebpush -> receiver (giải mã RFC 8291) -> service worker.
import { expect, test, type Browser, type BrowserContext, type CDPSession, type Page } from '@playwright/test'
import { createDecipheriv, createECDH, createPublicKey, createVerify, hkdfSync, randomBytes, type ECDH } from 'node:crypto'
import { mkdirSync, readFileSync } from 'node:fs'
import { createServer, type IncomingMessage, type Server } from 'node:http'
import { join, resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const DEV_DIR = process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local')
const USER = 'sales.mgr@vita.local'
const PASSWORD =
  (JSON.parse(readFileSync(join(DEV_DIR, 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.find((u) => u.user === USER)?.password ?? ''
const VAPID_PUBLIC = /^VAPID_PUBLIC_KEY=(.+)$/m.exec(readFileSync(join(DEV_DIR, 'vapid_dev.env'), 'utf8'))?.[1]?.trim() ?? ''
const PUSH = 'vita_erp.vita_core.push_api.'

const b64u = (b: Buffer): string => b.toString('base64url')
const fromB64u = (s: string): Buffer => Buffer.from(s, 'base64url')

interface Hit {
  path: string
  headers: IncomingMessage['headers']
  body: Buffer
}

class Receiver {
  readonly hits: Hit[] = []
  readonly status = new Map<string, number>()
  private server: Server
  port = 0
  constructor() {
    this.server = createServer((req, res) => {
      const chunks: Buffer[] = []
      req.on('data', (c: Buffer) => chunks.push(c))
      req.on('end', () => {
        const path = req.url ?? ''
        this.hits.push({ path, headers: req.headers, body: Buffer.concat(chunks) })
        res.statusCode = this.status.get(path) ?? 201
        res.end()
      })
    })
  }
  async start(): Promise<void> {
    await new Promise<void>((ok) => this.server.listen(0, '127.0.0.1', ok))
    const addr = this.server.address()
    this.port = typeof addr === 'object' && addr !== null ? addr.port : 0
  }
  stop(): void {
    this.server.close()
  }
  url(path: string): string {
    return `http://127.0.0.1:${this.port}${path}`
  }
  hitsAt(path: string): Hit[] {
    return this.hits.filter((h) => h.path === path)
  }
}

interface Device {
  ecdh: ECDH
  pub: Buffer
  auth: Buffer
}
function newDevice(): Device {
  const ecdh = createECDH('prime256v1')
  ecdh.generateKeys()
  return { ecdh, pub: ecdh.getPublicKey(), auth: randomBytes(16) }
}

const hk = (ikm: Buffer, salt: Buffer, info: Buffer, len: number): Buffer => Buffer.from(hkdfSync('sha256', ikm, salt, info, len))

/** RFC 8291 / RFC 8188 (aes128gcm), một bản ghi: giải mã payload như trình duyệt làm. */
function decrypt(body: Buffer, d: Device): string {
  const salt = body.subarray(0, 16)
  const idLen = body[20] ?? 0
  const serverPub = body.subarray(21, 21 + idLen)
  const cipher = body.subarray(21 + idLen)
  const prk = hk(d.ecdh.computeSecret(serverPub), d.auth, Buffer.concat([Buffer.from('WebPush: info\0'), d.pub, serverPub]), 32)
  const cek = hk(prk, salt, Buffer.from('Content-Encoding: aes128gcm\0'), 16)
  const nonce = hk(prk, salt, Buffer.from('Content-Encoding: nonce\0'), 12)
  const dec = createDecipheriv('aes-128-gcm', cek, nonce)
  dec.setAuthTag(cipher.subarray(cipher.length - 16))
  const plain = Buffer.concat([dec.update(cipher.subarray(0, cipher.length - 16)), dec.final()])
  let i = plain.length - 1
  while (i >= 0 && plain[i] === 0) i -= 1
  if (plain[i] !== 2) throw new Error('thiếu dấu kết thúc bản ghi aes128gcm')
  return plain.subarray(0, i).toString('utf8')
}

/** Kiểm `Authorization: vapid t=JWT,k=KEY`: khoá khớp cấu hình dev-live, chữ ký ES256 đúng, aud là receiver. */
function checkVapid(auth: string | undefined, aud: string): void {
  expect(auth, 'thiếu Authorization').toBeDefined()
  const m = /^vapid t=([^,]+),k=(.+)$/i.exec(auth ?? '')
  expect(m, `Authorization không đúng dạng vapid t=...,k=...: ${(auth ?? '').slice(0, 24)}`).not.toBeNull()
  const [head = '', claims = '', sig = ''] = (m?.[1] ?? '').split('.')
  expect(m?.[2]).toBe(VAPID_PUBLIC)
  const raw = fromB64u(m?.[2] ?? '')
  const key = createPublicKey({ key: { kty: 'EC', crv: 'P-256', x: b64u(raw.subarray(1, 33)), y: b64u(raw.subarray(33, 65)) }, format: 'jwk' })
  const v = createVerify('SHA256')
  v.update(`${head}.${claims}`)
  expect(v.verify({ key, dsaEncoding: 'ieee-p1363' }, fromB64u(sig)), 'chữ ký JWT ES256 sai').toBe(true)
  const c = JSON.parse(fromB64u(claims).toString('utf8')) as { aud: string; exp: number; sub: string }
  expect(c.aud).toBe(aud)
  expect(c.exp * 1000).toBeGreaterThan(Date.now())
  expect(c.sub).toMatch(/^(mailto:|https:)/)
}

async function openAccount(ctx: BrowserContext, errors: string[]): Promise<Page> {
  const page = await ctx.newPage()
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text().slice(0, 240)}`)
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e).slice(0, 240)}`))
  page.on('response', (r) => {
    if (r.status() >= 400 && r.url().startsWith(BASE)) errors.push(`HTTP ${r.status()}: ${r.url().slice(BASE.length, BASE.length + 100)}`)
  })
  return page
}

async function newCtx(browser: Browser): Promise<BrowserContext> {
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  await ctx.grantPermissions(['notifications'], { origin: BASE })
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: USER, pwd: PASSWORD } })
  expect(r.status(), 'đăng nhập').toBe(200)
  return ctx
}

async function pushConfig(ctx: BrowserContext): Promise<{ enabled: boolean; public_key: string; subscribed: number; max_devices: number }> {
  const r = await ctx.request.get(`${BASE}/api/method/${PUSH}push_config`)
  expect(r.status()).toBe(200)
  return ((await r.json()) as { message: { enabled: boolean; public_key: string; subscribed: number; max_devices: number } }).message
}

async function call(ctx: BrowserContext, method: string, data: Record<string, unknown> = {}): Promise<{ status: number; body: string }> {
  const r = await ctx.request.post(`${BASE}/api/method/${PUSH}${method}`, { data })
  return { status: r.status(), body: await r.text() }
}

test.describe.configure({ mode: 'serial' })

test('cấu hình: dev-live bật push bằng khoá dev, không lộ khoá riêng', async ({ browser }) => {
  const ctx = await newCtx(browser)
  const cfg = await pushConfig(ctx)
  expect(cfg.enabled).toBe(true)
  expect(cfg.public_key).toBe(VAPID_PUBLIC)
  expect(cfg.max_devices).toBe(10)
  const raw = await (await ctx.request.get(`${BASE}/api/method/${PUSH}push_config`)).text()
  const priv = /^VAPID_PRIVATE_KEY=(.+)$/m.exec(readFileSync(join(DEV_DIR, 'vapid_dev.env'), 'utf8'))?.[1]?.trim() ?? 'x'
  expect(raw).not.toContain(priv)
  // RBAC: khách chưa đăng nhập không dùng được API
  const anon = await browser.newContext({ baseURL: BASE })
  const r = await anon.request.post(`${BASE}/api/method/${PUSH}push_subscribe`, { data: { endpoint: 'https://fcm.googleapis.com/x', p256dh: 'AAAAAAAAAA', auth: 'AAAAAAAAAA' } })
  expect([401, 403]).toContain(r.status())
  await anon.close()
  await ctx.close()
})

test('đăng ký THẬT với trình duyệt: bật/tắt ở Cài đặt cá nhân (headless có thể không tới FCM)', async ({ browser }) => {
  const ctx = await newCtx(browser)
  const errors: string[] = []
  const page = await openAccount(ctx, errors)
  await page.goto('/vita/account')
  await expect(page.getByTestId('push-status')).toHaveText('Chưa bật')
  const subs0 = (await pushConfig(ctx)).subscribed
  await page.getByTestId('push-toggle').click()
  await expect(page.getByTestId('push-status')).toHaveText(/Đang bật|Chưa bật/, { timeout: 30_000 })
  const on = (await page.getByTestId('push-status').innerText()) === 'Đang bật'
  if (on) {
    test.info().annotations.push({ type: 'real-subscribe', description: 'Chromium đăng ký được với dịch vụ đẩy thật' })
    await expect.poll(async () => (await pushConfig(ctx)).subscribed).toBe(subs0 + 1)
    await page.getByTestId('push-toggle').click()
    await expect(page.getByTestId('push-status')).toHaveText('Chưa bật')
    await expect.poll(async () => (await pushConfig(ctx)).subscribed).toBe(subs0)
    expect(errors, errors.join('\n')).toEqual([])
  } else {
    // Không tới được dịch vụ đẩy (headless/không mạng): UI phải báo lỗi rõ ràng, không treo, không lưu gì lên server.
    test.info().annotations.push({ type: 'real-subscribe', description: 'KHÔNG đăng ký được thật trong môi trường này; kiểm bằng test mock bên dưới' })
    await expect(page.getByTestId('push-error')).toContainText(/dịch vụ thông báo|không hỗ trợ|không cho phép/i)
    expect((await pushConfig(ctx)).subscribed).toBe(subs0)
    const unexpected = errors.filter((e) => !/push service error|Registration failed|AbortError|incognito|HTTP 4\d\d/i.test(e))
    expect(unexpected, unexpected.join('\n')).toEqual([])
  }
  await ctx.close()
})

test('chuỗi đầy đủ với service worker thật + receiver cục bộ: bật -> API lưu -> gửi thử -> giải mã -> SW hiện thông báo -> tắt xoá', async ({ browser }) => {
  const rx = new Receiver()
  await rx.start()
  const dev = newDevice()
  const ep = rx.url(`/push/${b64u(randomBytes(9))}`)
  const gone = rx.url(`/gone/${b64u(randomBytes(9))}`)
  rx.status.set(new URL(gone).pathname, 410)
  const ctx = await newCtx(browser)
  await call(ctx, 'push_unsubscribe') // dọn máy còn sót của lần chạy trước (endpoint chết sẽ làm job thử lại chờ lâu)
  const errors: string[] = []
  // Thay PushManager.subscribe/getSubscription ở tầng trình duyệt: endpoint trỏ receiver, khoá do test giữ.
  await ctx.addInitScript(
    ({ endpoint, p256dh, auth }: { endpoint: string; p256dh: string; auth: string }) => {
      const toBuf = (s: string): ArrayBuffer => {
        const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/'))
        const u = new Uint8Array(bin.length)
        for (let i = 0; i < bin.length; i += 1) u[i] = bin.charCodeAt(i)
        return u.buffer
      }
      let cur: unknown = null
      const make = (): unknown => ({
        endpoint,
        expirationTime: null,
        options: { userVisibleOnly: true },
        getKey: (n: string): ArrayBuffer | null => (n === 'p256dh' ? toBuf(p256dh) : n === 'auth' ? toBuf(auth) : null),
        unsubscribe: (): Promise<boolean> => {
          cur = null
          return Promise.resolve(true)
        },
      })
      PushManager.prototype.subscribe = (): Promise<PushSubscription> => {
        cur ??= make()
        return Promise.resolve(cur as PushSubscription)
      }
      PushManager.prototype.getSubscription = (): Promise<PushSubscription | null> => Promise.resolve(cur as PushSubscription | null)
    },
    { endpoint: ep, p256dh: b64u(dev.pub), auth: b64u(dev.auth) },
  )
  const page = await openAccount(ctx, errors)
  const cdp: CDPSession = await ctx.newCDPSession(page)
  let registrationId = ''
  cdp.on('ServiceWorker.workerRegistrationUpdated', (e: { registrations: { registrationId: string; scopeURL: string }[] }) => {
    const r = e.registrations.find((x) => x.scopeURL.startsWith(BASE))
    if (r) registrationId = r.registrationId
  })
  await cdp.send('ServiceWorker.enable')

  await page.goto('/vita/account')
  await expect(page.getByTestId('push-status')).toHaveText('Chưa bật')
  const before = (await pushConfig(ctx)).subscribed

  // Bật: UI -> service worker đăng ký thật -> push_subscribe 200
  const subscribeCall = page.waitForResponse((r) => r.url().includes(`${PUSH}push_subscribe`))
  await page.getByTestId('push-toggle').click()
  expect((await subscribeCall).status()).toBe(200)
  await expect(page.getByTestId('push-status')).toHaveText('Đang bật')
  await expect(page.getByTestId('push-devices')).toContainText(`${before + 1} / 10`)
  await expect.poll(async () => (await pushConfig(ctx)).subscribed).toBe(before + 1)
  const scope = await page.evaluate(async () => (await navigator.serviceWorker.getRegistration('/'))?.scope ?? '')
  expect(scope).toBe(`${BASE}/`)
  expect(await page.evaluate(() => navigator.serviceWorker.getRegistration('/').then((r) => r?.active?.scriptURL ?? ''))).toBe(`${BASE}/sw.js`)

  // Ảnh bằng chứng cho trạng thái đang bật (3 độ rộng)
  mkdirSync(PROOF_DIR, { recursive: true })
  await page.getByRole('status').filter({ hasText: 'Đã bật thông báo đẩy' }).waitFor({ state: 'detached', timeout: 10_000 }).catch(() => undefined) // đợi toast tắt cho ảnh sạch
  for (const [w, h] of [
    [1440, 900],
    [768, 1024],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width: w, height: h })
    await page.getByTestId('push-panel').scrollIntoViewIfNeeded()
    await page.screenshot({ path: join(PROOF_DIR, `push_settings_${w}.png`) })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow, `tràn ngang ở ${w}px`).toBeLessThanOrEqual(0)
  }
  await page.setViewportSize({ width: 1440, height: 900 })

  // Gửi thử: server -> pywebpush -> receiver
  await page.getByTestId('push-test').click()
  await expect.poll(() => rx.hitsAt(new URL(ep).pathname).length, { timeout: 15_000 }).toBe(1)
  const hit = rx.hitsAt(new URL(ep).pathname)[0]
  expect(hit).toBeDefined()
  if (!hit) return
  expect(hit.headers['content-encoding']).toBe('aes128gcm')
  expect(Number(hit.headers['ttl'])).toBeGreaterThan(0)
  checkVapid(hit.headers['authorization'], `http://127.0.0.1:${rx.port}`)
  const plain = decrypt(hit.body, dev)
  const msg = JSON.parse(plain) as { title: string; body: string; url: string }
  expect(msg).toMatchObject({ title: 'Thông báo thử từ Vita', url: '/vita/account' })
  expect(msg.body.length).toBeGreaterThan(5)

  // Cùng payload đi qua service worker THẬT (CDP deliverPushMessage): thông báo hiện đúng nội dung
  await expect.poll(() => registrationId, { timeout: 10_000 }).not.toBe('')
  await cdp.send('ServiceWorker.deliverPushMessage', { origin: BASE, registrationId, data: plain })
  await expect
    .poll(
      () =>
        page.evaluate(async () => {
          const reg = await navigator.serviceWorker.getRegistration('/')
          return (await reg?.getNotifications())?.map((n) => ({ title: n.title, body: n.body, url: (n.data as { url?: string } | null)?.url })) ?? []
        }),
      { timeout: 10_000 },
    )
    .toEqual([{ title: msg.title, body: msg.body, url: '/vita/account' }])

  // Hết hạn: endpoint trả 410 -> server tự xoá thiết bị đó
  const reg2 = await call(ctx, 'push_subscribe', { endpoint: gone, p256dh: b64u(newDevice().pub), auth: b64u(randomBytes(16)), user_agent: 'live-test' })
  expect(reg2.status).toBe(200)
  expect((await pushConfig(ctx)).subscribed).toBe(before + 2)
  await page.waitForTimeout(10_500) // hết giãn cách 10 giây của push_test
  await page.getByTestId('push-test').click()
  await expect.poll(() => rx.hitsAt(new URL(gone).pathname).length, { timeout: 15_000 }).toBe(1)
  await expect.poll(async () => (await pushConfig(ctx)).subscribed, { timeout: 10_000 }).toBe(before + 1)

  // Giãn cách: gửi thử liên tiếp bị từ chối rõ ràng
  await page.getByTestId('push-test').click()
  await expect(page.getByTestId('push-error')).toContainText(/đợi/)
  expect(await call(ctx, 'push_test').then((r) => r.status)).toBe(400)

  // Chống SSRF: endpoint trong mạng nội bộ khác loopback bị từ chối kể cả ở dev
  for (const bad of ['http://10.0.0.5/x', 'https://169.254.169.254/x', 'http://evil.example.com/x']) {
    const r = await call(ctx, 'push_subscribe', { endpoint: bad, p256dh: b64u(dev.pub), auth: b64u(dev.auth) })
    expect(r.status, bad).toBe(400)
  }

  // Tắt: push_unsubscribe 200 -> server xoá, UI về "Chưa bật"
  const unsub = page.waitForResponse((r) => r.url().includes(`${PUSH}push_unsubscribe`))
  await page.getByTestId('push-toggle').click()
  expect((await unsub).status()).toBe(200)
  await expect(page.getByTestId('push-status')).toHaveText('Chưa bật')
  await expect.poll(async () => (await pushConfig(ctx)).subscribed).toBe(before)

  // Lỗi 400 ở trên là chủ ý (asserted); mọi lỗi còn lại bị cấm
  const unexpected = errors.filter((e) => !/HTTP 400: .*(push_test|push_subscribe)/.test(e) && !/status of 400/.test(e))
  expect(unexpected, unexpected.join('\n')).toEqual([])
  rx.stop()
  await ctx.close()
})

test('trạng thái quyền: bị chặn -> cảnh báo + hướng dẫn, nút bật vô hiệu; ảnh 3 độ rộng', async ({ browser }) => {
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } }) // không cấp quyền
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: USER, pwd: PASSWORD } })
  expect(r.status()).toBe(200)
  await ctx.addInitScript(() => {
    Object.defineProperty(Notification, 'permission', { get: () => 'denied' })
  })
  const errors: string[] = []
  const page = await openAccount(ctx, errors)
  await page.goto('/vita/account')
  await expect(page.getByTestId('push-status')).toHaveText('Bị trình duyệt chặn')
  await expect(page.getByTestId('push-reason')).toContainText('ổ khoá')
  await expect(page.getByTestId('push-toggle')).toBeDisabled()
  for (const [w, h] of [
    [1440, 900],
    [768, 1024],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width: w, height: h })
    await page.getByTestId('push-panel').scrollIntoViewIfNeeded()
    await page.screenshot({ path: join(PROOF_DIR, `push_settings_denied_${w}.png`) })
  }
  expect(errors, errors.join('\n')).toEqual([])
  await ctx.close()
})
