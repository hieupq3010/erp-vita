import { callMethod, callRead } from './api'

/** Web Push: đăng ký service worker chỉ khi người dùng chủ động bật; khoá công khai do server cấp. */
const PUSH = 'vita_erp.vita_core.push_api.'

export interface PushConfig {
  enabled: boolean
  public_key: string
  subscribed: number
}

export const fetchPushConfig = (): Promise<PushConfig> => callRead(`${PUSH}push_config`)

export function pushSupported(): boolean {
  return typeof navigator !== 'undefined' && 'serviceWorker' in navigator && typeof window !== 'undefined' && 'PushManager' in window && 'Notification' in window
}

/** Lý do không bật được (hiển thị cho người dùng) hoặc null nếu bật được. */
export function pushUnavailableReason(cfg: PushConfig | null, supported: boolean, permission: string): string | null {
  if (!supported) return 'Trình duyệt này không hỗ trợ thông báo đẩy.'
  if (cfg === null || !cfg.enabled) return 'Quản trị viên chưa cấu hình khoá thông báo đẩy cho hệ thống.'
  if (permission === 'denied') return 'Bạn đã chặn thông báo cho trang này trong trình duyệt. Hãy cho phép lại ở phần cài đặt trang.'
  return null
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

async function registration(): Promise<ServiceWorkerRegistration> {
  return navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`)
}

/** Máy này đã đăng ký đẩy chưa (không đăng ký service worker mới nếu chưa có). */
export async function thisDeviceSubscribed(): Promise<boolean> {
  if (!pushSupported()) return false
  const reg = await navigator.serviceWorker.getRegistration(import.meta.env.BASE_URL)
  return (await reg?.pushManager.getSubscription()) != null
}

export async function enablePush(cfg: PushConfig): Promise<void> {
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') throw new Error('Bạn chưa cho phép thông báo cho trang này.')
  const reg = await registration()
  await navigator.serviceWorker.ready
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToBytes(cfg.public_key) }))
  await callMethod(`${PUSH}push_subscribe`, { endpoint: sub.endpoint, p256dh: b64url(sub.getKey('p256dh')), auth: b64url(sub.getKey('auth')), user_agent: navigator.userAgent })
}

export async function disablePush(): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration(import.meta.env.BASE_URL)
  const sub = await reg?.pushManager.getSubscription()
  if (sub == null) return
  await callMethod(`${PUSH}push_unsubscribe`, { endpoint: sub.endpoint })
  await sub.unsubscribe()
}
