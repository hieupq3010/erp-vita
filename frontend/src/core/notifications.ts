import { reactive } from 'vue'
import { can } from './access'
import { callRead } from './api'
import { methodPath } from './docConfig'
import { session } from './session'
import type { ShellNotice } from '../design-system/shellTypes'

/** Thông báo = phiếu đang chờ chính người dùng duyệt (hàng đợi thật của mod_approvals). Không đếm giả. */
export const notices = reactive<{ items: ShellNotice[] }>({ items: [] })

interface QueueRow {
  name?: unknown
  ref_doctype?: unknown
  ref_name?: unknown
}

export async function refreshNotices(): Promise<void> {
  const b = session.data
  if (b === null || !can(b, 'mod_approvals', 'read')) {
    notices.items = []
    return
  }
  try {
    const r = await callRead<{ items: QueueRow[] }>(methodPath('mod_approvals', 'endpoints.my_queue'))
    notices.items = r.items.map((row) => ({
      id: String(row.name),
      text: `${String(row.ref_doctype ?? 'Phiếu')} ${String(row.ref_name ?? '')} chờ bạn duyệt`.trim(),
      route: `/vita/approvals/${encodeURIComponent(String(row.name))}`,
    }))
  } catch {
    notices.items = []
  }
}
