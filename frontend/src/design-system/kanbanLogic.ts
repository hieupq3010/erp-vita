/**
 * Logic thuần của BaseKanbanBoard: thứ tự thẻ trong cột, áp dụng và hoàn tác một lần kéo-thả (optimistic UI).
 * Không phụ thuộc Vue/DOM để kiểm thử bằng vitest.
 */

/** Trạng thái tạm của bảng: thẻ đang ở cột khác với server và thứ tự người dùng vừa sắp (chỉ trong phiên). */
export interface KanbanLocal {
  /** key thẻ -> key cột đích (optimistic, chờ server xác nhận). */
  readonly overrides: Readonly<Record<string, string>>
  /** key cột -> thứ tự key thẻ do người dùng kéo-thả. */
  readonly order: Readonly<Record<string, readonly string[]>>
}

export const EMPTY_LOCAL: KanbanLocal = { overrides: {}, order: {} }

/** Một lần kéo-thả đã diễn ra trên DOM: thẻ `key` từ cột `from` vào cột `to` với thứ tự cột mới. */
export interface KanbanMoveRecord {
  readonly key: string
  readonly from: string
  readonly to: string
  /** vị trí cũ của thẻ trong cột nguồn. */
  readonly fromIndex: number
  /** thứ tự key thẻ trong cột đích sau khi thả (đã gồm thẻ vừa kéo). */
  readonly toOrder: readonly string[]
  /** thứ tự key thẻ cột nguồn sau khi thả (đã bỏ thẻ vừa kéo); bằng `toOrder` khi kéo trong cùng cột. */
  readonly fromOrder: readonly string[]
}

/** Kết quả chạy trình xử lý `onMove` của trang: giữ (`ok`) hoặc hoàn tác (kèm lỗi để báo người dùng nếu có). */
type KanbanOutcome = { readonly ok: true } | { readonly ok: false; readonly error: unknown }

/** Cột hiệu lực của thẻ: ưu tiên bản optimistic. */
export function effectiveColumn(key: string, serverColumn: string | null, local: KanbanLocal): string | null {
  return local.overrides[key] ?? serverColumn
}

/** Sắp `keys` theo `order`; key không có trong `order` giữ thứ tự gốc và xếp sau. */
export function applyOrder(keys: readonly string[], order: readonly string[] | undefined): string[] {
  if (order === undefined || order.length === 0) return [...keys]
  const rank = new Map<string, number>()
  order.forEach((k, i) => rank.set(k, i))
  const known = keys.filter((k) => rank.has(k)).sort((a, b) => (rank.get(a) ?? 0) - (rank.get(b) ?? 0))
  return [...known, ...keys.filter((k) => !rank.has(k))]
}

/** Chia thẻ vào các cột theo cột hiệu lực và thứ tự cục bộ. Thẻ thuộc cột không khai báo bị bỏ. */
export function groupCards<T>(cards: readonly T[], keyOf: (c: T) => string, columnOf: (c: T) => string | null, columnKeys: readonly string[], local: KanbanLocal): Record<string, T[]> {
  const byKey = new Map<string, T>()
  const buckets: Record<string, string[]> = {}
  for (const col of columnKeys) buckets[col] = []
  for (const card of cards) {
    const key = keyOf(card)
    const col = effectiveColumn(key, columnOf(card), local)
    const bucket = col === null ? undefined : buckets[col]
    if (bucket === undefined) continue
    byKey.set(key, card)
    bucket.push(key)
  }
  const out: Record<string, T[]> = {}
  for (const col of columnKeys) {
    const keys = applyOrder(buckets[col] ?? [], local.order[col])
    out[col] = keys.flatMap((k) => {
      const c = byKey.get(k)
      return c === undefined ? [] : [c]
    })
  }
  return out
}

/** Áp dụng lần kéo-thả (optimistic). Kéo trong cùng cột chỉ đổi thứ tự. */
export function applyMove(local: KanbanLocal, m: KanbanMoveRecord): KanbanLocal {
  const order = { ...local.order, [m.to]: [...m.toOrder] }
  if (m.from !== m.to) order[m.from] = [...m.fromOrder]
  const overrides = { ...local.overrides }
  if (m.from !== m.to) overrides[m.key] = m.to
  return { overrides, order }
}

/** Hoàn tác đúng lần kéo-thả `m` (không đụng các thẻ khác đang chờ): về cột cũ, đúng vị trí cũ. */
export function revertMove(local: KanbanLocal, m: KanbanMoveRecord): KanbanLocal {
  const overrides = { ...local.overrides }
  delete overrides[m.key]
  const order = { ...local.order }
  if (m.from === m.to) {
    // kéo trong cột: đưa thẻ về vị trí cũ
    const rest = (order[m.to] ?? []).filter((k) => k !== m.key)
    rest.splice(Math.min(m.fromIndex, rest.length), 0, m.key)
    order[m.to] = rest
  } else {
    order[m.to] = (order[m.to] ?? []).filter((k) => k !== m.key)
    const src = (order[m.from] ?? []).filter((k) => k !== m.key)
    src.splice(Math.min(m.fromIndex, src.length), 0, m.key)
    order[m.from] = src
  }
  return { overrides, order }
}

/** Thẻ đã được server xác nhận: bỏ bản optimistic (props là nguồn chân lý), giữ thứ tự người dùng sắp. */
export function settleMove(local: KanbanLocal, key: string): KanbanLocal {
  if (!(key in local.overrides)) return local
  const overrides = { ...local.overrides }
  delete overrides[key]
  return { overrides, order: local.order }
}

/**
 * Chạy trình xử lý của trang. Hoàn tác khi: trả `false`, hoặc ném lỗi (server từ chối RBAC/guard chuyển trạng thái).
 * Trả `undefined`/`true` = giữ. Không bao giờ ném: lỗi đi vào kết quả để component báo qua toast.
 */
export async function runMove<A>(handler: ((arg: A) => Promise<boolean | void> | boolean | void) | undefined, arg: A): Promise<KanbanOutcome> {
  if (handler === undefined) return { ok: true }
  try {
    const r = await handler(arg)
    return r === false ? { ok: false, error: null } : { ok: true }
  } catch (e) {
    return { ok: false, error: e }
  }
}

/** Key thẻ kề bên theo hướng -1/+1 trong danh sách cột (bỏ qua cột không thả được); null nếu hết cột. */
export function adjacentColumn(columnKeys: readonly string[], current: string, dir: -1 | 1, accepts: (to: string) => boolean): string | null {
  let i = columnKeys.indexOf(current)
  if (i < 0) return null
  for (i += dir; i >= 0 && i < columnKeys.length; i += dir) {
    const k = columnKeys[i]
    if (k !== undefined && accepts(k)) return k
  }
  return null
}
