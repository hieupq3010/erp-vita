/* Service worker của Vita ERP: chỉ nhận Web Push và mở đúng trang khi bấm thông báo. Không cache dữ liệu. */
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = {}
  }
  const title = typeof data.title === 'string' && data.title !== '' ? data.title : 'Vita ERP'
  const url = typeof data.url === 'string' && data.url.startsWith('/') && !data.url.startsWith('//') ? data.url : '/vita'
  event.waitUntil(self.registration.showNotification(title, { body: typeof data.body === 'string' ? data.body : '', data: { url }, tag: url }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = (event.notification.data && event.notification.data.url) || '/vita'
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
      for (const w of wins) {
        if ('focus' in w && new URL(w.url).origin === self.location.origin) {
          if ('navigate' in w) void w.navigate(url)
          return w.focus()
        }
      }
      return self.clients.openWindow(url)
    }),
  )
})
