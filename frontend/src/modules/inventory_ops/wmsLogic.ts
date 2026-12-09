import { fromScaled, toScaled } from './logic'
import type { JobStage, TransferState } from './types'
import type { DeadlineBand, ExpiryBandX, TransferDoc, TransferLineView } from './wmsTypes'

type Tone = 'neutral' | 'info' | 'warning' | 'success' | 'danger'

/** Số lượng từ server ("400.0") -> chuỗi gọn ("400"); không đọc được thì giữ nguyên. */
export function qtyText(text: string): string {
  const v = toScaled(text)
  return v === null ? text : fromScaled(v)
}

export function expiryTone(band: ExpiryBandX): { label: string; tone: Tone } {
  switch (band) {
    case 'expired':
      return { label: 'Đã hết hạn', tone: 'danger' }
    case 'red':
      return { label: 'Dưới 6 tháng', tone: 'danger' }
    case 'yellow':
      return { label: 'Dưới 9 tháng', tone: 'warning' }
    case 'ok':
      return { label: 'Còn hạn dài', tone: 'success' }
    default:
      return { label: 'Không hạn', tone: 'neutral' }
  }
}

export function deadlineTone(band: DeadlineBand): { label: string; tone: Tone } | null {
  if (band === 'overdue') return { label: 'Quá hạn giao', tone: 'danger' }
  if (band === 'today') return { label: 'Giao hôm nay', tone: 'warning' }
  if (band === 'soon') return { label: 'Sắp đến hạn', tone: 'info' }
  return null
}

/** Quét/gõ mã: bỏ khoảng trắng; rỗng -> null. */
export function parseScan(raw: string): string | null {
  const t = raw.trim()
  return t === '' ? null : t
}

/** Thêm mã vào danh sách đã quét (không phân biệt hoa/thường); trả danh sách mới và cờ trùng. */
export function addScanned(list: readonly string[], code: string): { list: string[]; duplicate: boolean } {
  const dup = list.some((x) => x.toLowerCase() === code.toLowerCase())
  return { list: [...list, code], duplicate: dup }
}

/** Chỉ số mới khi dời phần tử `i` theo hướng; kẹp trong biên. */
export function movedIndex(i: number, dir: -1 | 1, len: number): number {
  return Math.max(0, Math.min(len - 1, i + dir))
}

export const STAGE_TONE: Readonly<Record<JobStage, Tone>> = {
  'Cần soạn': 'info',
  'Đã soạn': 'info',
  'Chờ gửi': 'danger',
  'Đang giao': 'warning',
  'Hoàn tất': 'success',
  'Giao lỗi': 'danger',
  'Hủy': 'neutral',
}

/** Lô của dòng: lô chỉ định (khoá) hoặc gợi ý FEFO. */
export function lineLotText(lot: string, picks: readonly { readonly lot: string; readonly qty: string }[]): string {
  if (lot !== '') return `${lot} (lô chỉ định)`
  return picks.length === 0 ? '—' : picks.map((p) => `${p.lot} x ${qtyText(p.qty)}`).join(', ')
}

/** Đọc payload JSON của phiếu điều chuyển (Vita Inventory Op). */
export function parseTransfer(name: string, status: string, payload: string): TransferDoc | null {
  try {
    const p = JSON.parse(payload) as { source?: unknown; dest?: unknown; lines?: unknown }
    if (typeof p.source !== 'string' || typeof p.dest !== 'string' || !Array.isArray(p.lines)) return null
    return { name, status: status as TransferState, source: p.source, dest: p.dest, lines: p.lines as TransferLineView[] }
  } catch {
    return null
  }
}

/** Số lượng còn phải nhận của một dòng điều chuyển (chuỗi thập phân). */
export function transferOutstanding(l: TransferLineView): string {
  const q = toScaled(l.qty) ?? 0n
  const r = toScaled(l.received) ?? 0n
  const t = toScaled(l.returned) ?? 0n
  const left = q - r - t
  return fromScaled(left < 0n ? 0n : left)
}
