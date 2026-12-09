import { reactive } from 'vue'
import { can } from './access'
import { callMethod, callRead } from './api'
import { methodPath } from './docConfig'
import { session } from './session'
import type { ShellNotice } from '../design-system/shellTypes'

/**
 * Chuông = phiếu đang chờ chính người dùng duyệt (hàng đợi mod_approvals) + thông báo trong ứng dụng
 * của trung tâm thông báo (`vita_core.notify`: deal quá hạn SLA, ...). Không đếm giả.
 */
export const notices = reactive<{ items: ShellNotice[] }>({ items: [] })

const NOTIFY = 'vita_erp.vita_core.notify_api.'
const HUB_PREFIX = 'n:'

interface QueueRow {
  name?: unknown
  ref_doctype?: unknown
  ref_name?: unknown
}
interface HubRow {
  name: string
  title: string
  route: string
  is_read: boolean
}

async function approvalNotices(): Promise<ShellNotice[]> {
  const b = session.data
  if (b === null || !can(b, 'mod_approvals', 'read')) return []
  try {
    const r = await callRead<{ items: QueueRow[] }>(methodPath('mod_approvals', 'endpoints.my_queue'))
    return r.items.map((row) => ({
      id: String(row.name),
      text: `${String(row.ref_doctype ?? 'Phiếu')} ${String(row.ref_name ?? '')} chờ bạn duyệt`.trim(),
      route: `/vita/approvals/${encodeURIComponent(String(row.name))}`,
    }))
  } catch {
    return []
  }
}

async function hubNotices(): Promise<ShellNotice[]> {
  if (session.data === null) return []
  try {
    const r = await callRead<{ items: HubRow[] }>(`${NOTIFY}my_notifications`)
    return r.items.filter((n) => !n.is_read).map((n) => ({ id: `${HUB_PREFIX}${n.name}`, text: n.title, route: n.route || '/vita' }))
  } catch {
    return []
  }
}

export async function refreshNotices(): Promise<void> {
  const [a, h] = await Promise.all([approvalNotices(), hubNotices()])
  notices.items = [...a, ...h]
}

/** Mở một thông báo trung tâm thì đánh dấu đã đọc (phiếu duyệt tự hết khi được xử lý). */
export function openNotice(id: string): void {
  if (!id.startsWith(HUB_PREFIX)) return
  const name = id.slice(HUB_PREFIX.length)
  notices.items = notices.items.filter((n) => n.id !== id)
  void callMethod(`${NOTIFY}mark_read`, { names: JSON.stringify([name]) }).catch(() => undefined)
}
