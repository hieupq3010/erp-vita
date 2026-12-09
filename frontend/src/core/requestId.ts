/** UUID v4 cho X-Request-ID: dùng crypto.randomUUID, không có thì dựng từ getRandomValues, cuối cùng mới tới Math.random. */
export function newRequestId(): string {
  const c = (globalThis as { crypto?: Partial<Crypto> }).crypto
  if (c?.randomUUID) return c.randomUUID()
  const b = new Uint8Array(16)
  if (c?.getRandomValues) c.getRandomValues(b)
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256)
  b[6] = ((b[6] ?? 0) & 0x0f) | 0x40
  b[8] = ((b[8] ?? 0) & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0'))
  return `${h.slice(0, 4).join('')}-${h.slice(4, 6).join('')}-${h.slice(6, 8).join('')}-${h.slice(8, 10).join('')}-${h.slice(10).join('')}`
}

/** Đọc csrf token do trang www/vita nhúng vào window.__VITA__ (rỗng khi chạy dev/mock). */
export function csrfFrom(boot: unknown): string {
  if (typeof boot !== 'object' || boot === null) return ''
  const v = (boot as { csrf?: unknown }).csrf
  return typeof v === 'string' ? v : ''
}
