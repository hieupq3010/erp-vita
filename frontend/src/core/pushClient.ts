import { callMethod, callRead } from './api'
import type { StatusTone } from './status'

/** Web Push: đăng ký service worker chỉ khi người dùng chủ động bật; khoá công khai do server cấp. */
const PUSH = 'vita_erp.vita_core.push_api.'
const SYNCED_KEY = 'vita.push.syncedEndpoint'

export interface PushConfig {
  enabled: boolean
  public_key: string
  subscribed: number
  /** Số máy tối đa mỗi người; server tự gỡ máy cũ nhất khi vượt. */
  max_devices?: number
}

export const fetchPushConfig = (): Promise<PushConfig> => callRead(`${PUSH}push_config`)

export const sendTestPush = (): Promise<{ queued: boolean; devices: number }> => callMethod(`${PUSH}push_test`, {})

export function pushSupported(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    typeof window !== 'undefined' &&
    window.isSecureContext &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  )
}

export function pushPermission(): NotificationPermission | 'unsupported' {
  return pushSupported() ? Notification.permission : 'unsupported'
}

/** Lý do không bật được (hiển thị cho người dùng) hoặc null nếu bật được. */
export function pushUnavailableReason(cfg: PushConfig | null, supported: boolean, permission: string): string | null {
  if (!supported) return 'Trình duyệt này không hỗ trợ thông báo đẩy (cần HTTPS hoặc localhost).'
  if (cfg === null || !cfg.enabled) return 'Quản trị viên chưa cấu hình khoá thông báo đẩy cho hệ thống.'
  if (permission === 'denied') return 'Bạn đã chặn thông báo cho trang này. Bấm biểu tượng ổ khoá cạnh địa chỉ trang, chọn Thông báo là Cho phép rồi tải lại trang.'
  return null
}

type PushKind = 'unsupported' | 'unconfigured' | 'denied' | 'on' | 'off'

interface PushState {
  readonly kind: PushKind
  readonly label: string
  readonly tone: StatusTone
  /** Câu giải thích dưới tiêu đề; rỗng khi không cần. */
  readonly message: string
  readonly canToggle: boolean
}

/** Trạng thái hiển thị của khối "Thông báo đẩy" từ cấu hình server, khả năng trình duyệt, quyền và thiết bị. */
export function derivePushState(cfg: PushConfig | null, supported: boolean, permission: string, deviceOn: boolean): PushState {
  if (deviceOn && supported) return { kind: 'on', label: 'Đang bật', tone: 'success', message: 'Máy này nhận thông báo của Vita ngay cả khi không mở trang.', canToggle: true }
  const reason = pushUnavailableReason(cfg, supported, permission)
  if (!supported) return { kind: 'unsupported', label: 'Không hỗ trợ', tone: 'neutral', message: reason ?? '', canToggle: false }
  if (cfg === null || !cfg.enabled) return { kind: 'unconfigured', label: 'Chưa cấu hình', tone: 'neutral', message: reason ?? '', canToggle: false }
  if (permission === 'denied') return { kind: 'denied', label: 'Bị trình duyệt chặn', tone: 'warning', message: reason ?? '', canToggle: false }
  return { kind: 'off', label: 'Chưa bật', tone: 'neutral', message: 'Nhận thông báo của Vita ngay cả khi không mở trang, chỉ trên máy này.', canToggle: true }
}

/** Lỗi của trình duyệt khi đăng ký đẩy -> câu tiếng Việt cho người dùng. */
export function pushErrorMessage(e: unknown, fallback: string): string {
  const name = e instanceof Error ? e.name : ''
  if (name === 'NotAllowedError') return 'Trình duyệt không cho phép thông báo. Hãy cho phép thông báo cho trang này rồi thử lại.'
  if (name === 'AbortError') return 'Không kết nối được dịch vụ thông báo của trình duyệt. Kiểm tra mạng rồi thử lại.'
  if (name === 'NotSupportedError' || name === 'SecurityError') return 'Trình duyệt hoặc địa chỉ trang này không hỗ trợ thông báo đẩy (cần HTTPS).'
  if (name === 'InvalidStateError') return 'Đăng ký thông báo của máy này đang ở trạng thái cũ. Hãy tắt rồi bật lại.'
  return e instanceof Error && e.message !== '' ? e.message : fallback
}

/** Khoá VAPID công khai dạng base64url -> byte cho pushManager.subscribe. */
export function urlBase64ToBytes(b64: string): Uint8Array<ArrayBuffer> {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4)
  const raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'))
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i)
  return out
}

function b64url(buf: ArrayBuffer | null): string {
  if (buf === null) return ''
  let s = ''
  for (const b of new Uint8Array(buf)) s += String.fromCharCode(b)
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

const SW_URL = (): string => `${import.meta.env.BASE_URL}sw.js`
const SW_SCOPE = (): string => import.meta.env.BASE_URL

/**
 * Chờ worker của chính đăng ký này chạy xong. Không dùng `navigator.serviceWorker.ready`: nó chỉ trả
 * đăng ký có scope phủ trang hiện tại, mà bản build đặt sw.js ở /assets/vita_erp/vita/ (scope khác /vita/).
 */
function whenActive(reg: ServiceWorkerRegistration): Promise<ServiceWorkerRegistration> {
  if (reg.active !== null) return Promise.resolve(reg)
  return new Promise((resolve, reject) => {
    const worker = reg.installing ?? reg.waiting
    if (worker === null) {
      reject(new Error('Service worker không khởi động được.'))
      return
    }
    const timer = setTimeout(() => reject(new Error('Service worker khởi động quá lâu.')), 15_000)
    worker.addEventListener('statechange', () => {
      if (worker.state === 'activated') {
        clearTimeout(timer)
        resolve(reg)
      } else if (worker.state === 'redundant') {
        clearTimeout(timer)
        reject(new Error('Service worker bị trình duyệt từ chối.'))
      }
    })
  })
}

async function registration(): Promise<ServiceWorkerRegistration> {
  const reg = await navigator.serviceWorker.register(SW_URL(), { scope: SW_SCOPE(), updateViaCache: 'none' })
  return whenActive(reg)
}

async function existingSubscription(): Promise<PushSubscription | null> {
  const reg = await navigator.serviceWorker.getRegistration(SW_SCOPE())
  return (await reg?.pushManager.getSubscription()) ?? null
}

/** Máy này đã đăng ký đẩy chưa (không đăng ký service worker mới nếu chưa có). */
export async function thisDeviceSubscribed(): Promise<boolean> {
  if (!pushSupported()) return false
  return (await existingSubscription()) !== null
}

function remember(endpoint: string | null): void {
  try {
    if (endpoint === null) localStorage.removeItem(SYNCED_KEY)
    else localStorage.setItem(SYNCED_KEY, endpoint)
  } catch {
    /* chế độ riêng tư chặn localStorage: chỉ mất tối ưu, không mất chức năng */
  }
}

function toServer(sub: PushSubscription): Promise<unknown> {
  return callMethod(`${PUSH}push_subscribe`, { endpoint: sub.endpoint, p256dh: b64url(sub.getKey('p256dh')), auth: b64url(sub.getKey('auth')), user_agent: navigator.userAgent })
}

export async function enablePush(cfg: PushConfig): Promise<void> {
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') throw new Error('Bạn chưa cho phép thông báo cho trang này.')
  const reg = await registration()
  const had = await reg.pushManager.getSubscription()
  const sub = had ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToBytes(cfg.public_key) }))
  try {
    await toServer(sub)
  } catch (e) {
    if (had === null) await sub.unsubscribe() // server từ chối: không để trình duyệt giữ đăng ký mồ côi
    throw e
  }
  remember(sub.endpoint)
}

export async function disablePush(): Promise<void> {
  const sub = await existingSubscription()
  if (sub === null) return
  await callMethod(`${PUSH}push_unsubscribe`, { endpoint: sub.endpoint })
  await sub.unsubscribe()
  remember(null)
}

/**
 * Lúc mở ứng dụng: nếu máy đã bật đẩy mà endpoint khác lần đã báo server (trình duyệt tự đổi sau
 * `pushsubscriptionchange`), báo lại. Không gọi mạng khi máy chưa bật hoặc endpoint không đổi.
 */
export async function syncPushSubscription(): Promise<void> {
  try {
    if (!pushSupported() || Notification.permission !== 'granted') return
    const sub = await existingSubscription()
    if (sub === null || localStorage.getItem(SYNCED_KEY) === sub.endpoint) return
    await toServer(sub)
    remember(sub.endpoint)
  } catch {
    /* nền: lỗi mạng/phiên hết hạn sẽ thử lại ở lần mở sau */
  }
}

/** Service worker nhắn lại: bấm thông báo -> điều hướng trong SPA; đăng ký đổi -> đồng bộ lại. */
export function listenPushMessages(navigate: (path: string) => void): void {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
  navigator.serviceWorker.addEventListener('message', (ev: MessageEvent<unknown>) => {
    const d = ev.data as { type?: unknown; url?: unknown } | null
    if (d === null || typeof d !== 'object') return
    if (d.type === 'vita:navigate' && typeof d.url === 'string' && (d.url === '/vita' || d.url.startsWith('/vita/') || d.url.startsWith('/vita?'))) navigate(d.url)
    else if (d.type === 'vita:push-resubscribed') void syncPushSubscription()
  })
}
