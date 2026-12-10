/*
 * Service worker của Vita ERP: chỉ làm Web Push. Không cache dữ liệu, không chặn fetch.
 *
 * Đường dẫn và scope: bản build đặt file này ở /assets/vita_erp/vita/sw.js, scope mặc định
 * /assets/vita_erp/vita/ (không phủ /vita/). Push và notificationclick KHÔNG cần worker phủ trang nên
 * không cần header Service-Worker-Allowed; trang SPA không bị worker kiểm soát.
 * Cache-Control của sw.js nên là no-cache để bản mới đến máy ngay (xem deploy/canary/nginx-canary.conf.tpl).
 */
const APP_ROOT = '/vita'

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

/** Chỉ nhận đường dẫn nội bộ /vita, /vita/... : thông báo không được mở trang khác. */
function safeUrl(u) {
  if (typeof u !== 'string' || u.length > 300 || /[\u0000-\u001f\\]/.test(u) || u.includes('..')) return APP_ROOT
  return u === APP_ROOT || u.startsWith(APP_ROOT + '/') || u.startsWith(APP_ROOT + '?') || u.startsWith(APP_ROOT + '#') ? u : APP_ROOT
}

function parsePayload(event) {
  if (!event.data) return {}
  try {
    const d = event.data.json()
    return d !== null && typeof d === 'object' ? d : {}
  } catch {
    return { body: event.data.text().slice(0, 200) }
  }
}

self.addEventListener('push', (event) => {
  const data = parsePayload(event)
  const title = typeof data.title === 'string' && data.title !== '' ? data.title.slice(0, 120) : 'Vita ERP'
  const url = safeUrl(data.url)
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof data.body === 'string' ? data.body.slice(0, 300) : '',
      data: { url },
      tag: url,
      lang: 'vi',
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = safeUrl(event.notification.data && event.notification.data.url)
  event.waitUntil(
    (async () => {
      const wins = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      for (const w of wins) {
        let sameApp = false
        try {
          const u = new URL(w.url)
          sameApp = u.origin === self.location.origin && (u.pathname === APP_ROOT || u.pathname.startsWith(APP_ROOT + '/'))
        } catch {
          sameApp = false
        }
        if (!sameApp) continue
        try {
          await w.focus()
          w.postMessage({ type: 'vita:navigate', url }) // SPA tự router.push, không tải lại trang
          return
        } catch {
          /* cửa sổ đã đóng giữa chừng: thử cửa sổ khác / mở mới */
        }
      }
      await self.clients.openWindow(url)
    })(),
  )
})

// Trình duyệt tự đổi/hết hạn đăng ký: đăng ký lại bằng đúng khoá cũ rồi báo các trang đang mở.
// Worker không có CSRF token nên không gọi API được; trang gọi syncPushSubscription() ở lần mở kế tiếp.
self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil(
    (async () => {
      let sub = event.newSubscription || null
      if (!sub) {
        const key = event.oldSubscription && event.oldSubscription.options && event.oldSubscription.options.applicationServerKey
        if (!key) return
        sub = await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
      }
      const wins = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      for (const w of wins) w.postMessage({ type: 'vita:push-resubscribed', endpoint: sub.endpoint })
    })(),
  )
})
