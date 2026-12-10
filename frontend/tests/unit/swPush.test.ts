import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

/** Chạy public/sw.js (file thật) trên một `self` giả để kiểm push, notificationclick, pushsubscriptionchange. */
type Handler = (event: Record<string, unknown>) => void

interface FakeClient {
  url: string
  focus: ReturnType<typeof vi.fn>
  postMessage: ReturnType<typeof vi.fn>
}

function boot(clients: FakeClient[] = [], subscribe = vi.fn()) {
  const handlers = new Map<string, Handler>()
  const shown: { title: string; opts: Record<string, unknown> }[] = []
  const openWindow = vi.fn(() => Promise.resolve())
  const self = {
    location: { origin: 'https://erp.example' },
    skipWaiting: vi.fn(),
    addEventListener: (t: string, h: Handler) => handlers.set(t, h),
    clients: { claim: vi.fn(), matchAll: () => Promise.resolve(clients), openWindow },
    registration: {
      showNotification: (title: string, opts: Record<string, unknown>) => {
        shown.push({ title, opts })
        return Promise.resolve()
      },
      pushManager: { subscribe },
    },
  }
  new Function('self', readFileSync(resolve(__dirname, '../../public/sw.js'), 'utf8'))(self)
  const fire = async (type: string, extra: Record<string, unknown>): Promise<void> => {
    const waits: Promise<unknown>[] = []
    handlers.get(type)?.({ ...extra, waitUntil: (p: Promise<unknown>) => waits.push(p) })
    await Promise.all(waits)
  }
  return { fire, shown, openWindow, handlers }
}

const pushEvent = (payload: unknown) => ({ data: { json: () => payload, text: () => String(payload) } })

describe('sw.js push', () => {
  it('đăng ký đủ 5 sự kiện', () => {
    expect([...boot().handlers.keys()].sort()).toEqual(['activate', 'install', 'notificationclick', 'push', 'pushsubscriptionchange'])
  })

  it('hiện thông báo từ payload JSON, cắt độ dài, url nội bộ', async () => {
    const t = boot()
    await t.fire('push', pushEvent({ title: 'Duyệt PO', body: 'Cần duyệt', url: '/vita/approvals' }))
    expect(t.shown).toEqual([{ title: 'Duyệt PO', opts: { body: 'Cần duyệt', data: { url: '/vita/approvals' }, tag: '/vita/approvals', lang: 'vi' } }])
    await t.fire('push', pushEvent({ title: 'x'.repeat(500), body: 'y'.repeat(900), url: '/vita' }))
    expect((t.shown[1]?.title ?? '').length).toBe(120)
    expect(String(t.shown[1]?.opts['body']).length).toBe(300)
  })

  it('url ngoài /vita, có .., ký tự điều khiển hay giao thức khác -> về /vita', async () => {
    const t = boot()
    for (const bad of ['https://evil.example', '//evil.example', '/other', '/vita/../admin', '/vita\\x', '/vitality', '/vita/\u0000', 42, undefined]) {
      await t.fire('push', pushEvent({ title: 't', url: bad }))
    }
    expect(t.shown.every((s) => (s.opts['data'] as { url: string }).url === '/vita')).toBe(true)
    expect(t.shown).toHaveLength(9)
  })

  it('payload hỏng hoặc rỗng vẫn hiện thông báo mặc định, không ném lỗi', async () => {
    const t = boot()
    await t.fire('push', { data: { json: () => { throw new Error('bad json') }, text: () => 'văn bản thô' } })
    await t.fire('push', {})
    expect(t.shown[0]?.title).toBe('Vita ERP')
    expect(t.shown[0]?.opts['body']).toBe('văn bản thô')
    expect(t.shown[1]).toMatchObject({ title: 'Vita ERP', opts: { body: '' } })
  })
})

describe('sw.js notificationclick', () => {
  const client = (url: string): FakeClient => ({ url, focus: vi.fn(() => Promise.resolve()), postMessage: vi.fn() })
  const click = (url?: string) => ({ notification: { close: vi.fn(), data: url === undefined ? null : { url } } })

  it('có cửa sổ /vita: focus rồi nhắn SPA điều hướng, không mở cửa sổ mới', async () => {
    const win = client('https://erp.example/vita/home')
    const t = boot([client('https://other.example/vita'), win])
    const ev = click('/vita/approvals')
    await t.fire('notificationclick', ev)
    expect(ev.notification.close).toHaveBeenCalled()
    expect(win.focus).toHaveBeenCalled()
    expect(win.postMessage).toHaveBeenCalledWith({ type: 'vita:navigate', url: '/vita/approvals' })
    expect(t.openWindow).not.toHaveBeenCalled()
  })

  it('không có cửa sổ của app: mở cửa sổ mới tại url', async () => {
    const t = boot([client('https://erp.example/login'), client('https://other.example/vita/x')])
    await t.fire('notificationclick', click('/vita/hrm'))
    expect(t.openWindow).toHaveBeenCalledWith('/vita/hrm')
  })

  it('data thiếu hoặc url độc hại -> mở /vita', async () => {
    const t = boot()
    await t.fire('notificationclick', click())
    await t.fire('notificationclick', click('https://evil.example'))
    expect(t.openWindow.mock.calls).toEqual([['/vita'], ['/vita']])
  })

  it('focus lỗi (cửa sổ vừa đóng) thì thử cửa sổ khác rồi mới mở mới', async () => {
    const dead = client('https://erp.example/vita/a')
    dead.focus.mockRejectedValueOnce(new Error('closed'))
    const live = client('https://erp.example/vita/b')
    const t = boot([dead, live])
    await t.fire('notificationclick', click('/vita'))
    expect(live.postMessage).toHaveBeenCalledWith({ type: 'vita:navigate', url: '/vita' })
    expect(t.openWindow).not.toHaveBeenCalled()
  })
})

describe('sw.js pushsubscriptionchange', () => {
  it('đăng ký lại bằng khoá cũ rồi báo các trang đang mở', async () => {
    const sub = { endpoint: 'https://fcm.googleapis.com/new' }
    const subscribe = vi.fn(() => Promise.resolve(sub))
    const win = { url: 'https://erp.example/vita', focus: vi.fn(), postMessage: vi.fn() }
    const t = boot([win], subscribe)
    const key = new Uint8Array([1, 2, 3])
    await t.fire('pushsubscriptionchange', { oldSubscription: { options: { applicationServerKey: key } }, newSubscription: null })
    expect(subscribe).toHaveBeenCalledWith({ userVisibleOnly: true, applicationServerKey: key })
    expect(win.postMessage).toHaveBeenCalledWith({ type: 'vita:push-resubscribed', endpoint: sub.endpoint })
  })

  it('có sẵn newSubscription thì không đăng ký lại; thiếu khoá cũ thì bỏ qua', async () => {
    const subscribe = vi.fn()
    const t = boot([], subscribe)
    await t.fire('pushsubscriptionchange', { newSubscription: { endpoint: 'https://fcm.googleapis.com/n' } })
    await t.fire('pushsubscriptionchange', { oldSubscription: null, newSubscription: null })
    expect(subscribe).not.toHaveBeenCalled()
  })
})
