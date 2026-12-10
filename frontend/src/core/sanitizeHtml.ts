/**
 * Làm sạch HTML của trình soạn Chính sách ở phía trình duyệt (phản chiếu `html_sanitize.py`; server vẫn là nơi
 * chốt: bản lưu luôn là HTML đã lọc ở server). Hàm thuần dùng tokenizer chuỗi, không cần DOM nên chạy được trong vitest.
 * Chỉ giữ thẻ trong danh sách trắng; `a` chỉ giữ `href` an toàn; mọi thuộc tính khác bị bỏ.
 */

const ALLOWED = new Set(['p', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'ul', 'ol', 'li', 'h2', 'h3', 'h4', 'blockquote', 'a', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'span'])
const VOID = new Set(['br', 'hr'])
const DROP_WITH_CONTENT = new Set(['script', 'style', 'iframe', 'object', 'embed', 'noscript', 'template', 'svg', 'math', 'head', 'title', 'form', 'textarea', 'select', 'button', 'link', 'meta', 'base'])
const SAFE_SCHEMES = ['http:', 'https:', 'mailto:', 'tel:']
const MAX_HTML_BYTES = 200_000

const TOKEN = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][a-zA-Z0-9-]*)((?:"[^"]*"|'[^']*'|[^'">])*)>|<[^>]*$|[^<]+|</g
const ATTR = /([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g
const ENTITIES: Readonly<Record<string, string>> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' }

function decode(text: string): string {
  return text.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, (whole, body: string) => {
    if (body.startsWith('#x')) return codePoint(parseInt(body.slice(2), 16), whole)
    if (body.startsWith('#')) return codePoint(parseInt(body.slice(1), 10), whole)
    return ENTITIES[body] ?? whole
  })
}

function codePoint(n: number, fallback: string): string {
  return Number.isFinite(n) && n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : fallback
}

const escapeText = (s: string): string => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
const escapeAttr = (s: string): string => escapeText(s).replace(/"/g, '&quot;')

/** href an toàn đã escape, hoặc null (chặn javascript:, data:, vbscript:, kể cả chèn khoảng trắng/ký tự điều khiển). */
export function safeHref(value: string): string | null {
  const raw = decode(value).trim()
  const compact = raw.replace(/[\u0000- \u007f-\u009f]+/g, '').toLowerCase()
  if (compact === '') return null
  if ((compact.startsWith('#') || compact.startsWith('/')) && !compact.startsWith('//')) return escapeAttr(raw)
  if (SAFE_SCHEMES.some((s) => compact.startsWith(s))) return escapeAttr(raw)
  return null
}

function attrsOf(source: string): Map<string, string> {
  const out = new Map<string, string>()
  for (const m of source.matchAll(ATTR)) {
    const name = (m[1] ?? '').toLowerCase()
    if (!out.has(name)) out.set(name, m[2] ?? m[3] ?? m[4] ?? '')
  }
  return out
}

function openTag(tag: string, attrs: Map<string, string>): string {
  if (tag === 'a') {
    const href = safeHref(attrs.get('href') ?? '')
    return href === null ? '<a>' : `<a href="${href}" target="_blank" rel="noopener noreferrer">`
  }
  if (tag === 'td' || tag === 'th') {
    const extra = ['colspan', 'rowspan'].map((k) => (/^[1-9]\d?$/.test(attrs.get(k) ?? '') ? ` ${k}="${attrs.get(k) ?? ''}"` : '')).join('')
    return `<${tag}${extra}>`
  }
  return `<${tag}>`
}

function plainToHtml(text: string): string {
  return text
    .replace(/\r\n/g, '\n')
    .split(/\n\s*\n/)
    .map((b) => b.trim())
    .filter((b) => b !== '')
    .map((b) => `<p>${b.split('\n').map(escapeText).join('<br>')}</p>`)
    .join('')
}

export function sanitizeHtml(raw: string): string {
  const text = raw.slice(0, MAX_HTML_BYTES)
  if (!/<[a-zA-Z/!]/.test(text)) return plainToHtml(text.includes('&') ? decode(text) : text)
  const out: string[] = []
  const stack: string[] = []
  let skip = 0
  for (const m of text.matchAll(TOKEN)) {
    const [token, slash, rawTag, rawAttrs] = m
    if (rawTag === undefined) {
      if (token.startsWith('<!--') || token.startsWith('<')) continue // chú thích, thẻ dở dang
      if (skip === 0) out.push(escapeText(decode(token)))
      continue
    }
    const tag = rawTag.toLowerCase()
    if (slash === '/') {
      if (skip > 0) {
        if (DROP_WITH_CONTENT.has(tag)) skip -= 1
        continue
      }
      if (!ALLOWED.has(tag) || VOID.has(tag) || !stack.includes(tag)) continue
      for (let top = stack.pop(); top !== undefined; top = stack.pop()) {
        out.push(`</${top}>`)
        if (top === tag) break
      }
      continue
    }
    if (skip > 0) {
      if (DROP_WITH_CONTENT.has(tag)) skip += 1
      continue
    }
    if (DROP_WITH_CONTENT.has(tag)) {
      skip = 1
      continue
    }
    if (!ALLOWED.has(tag)) continue
    if (VOID.has(tag)) {
      out.push(`<${tag}>`)
      continue
    }
    stack.push(tag)
    out.push(openTag(tag, attrsOf(rawAttrs ?? '')))
  }
  for (let top = stack.pop(); top !== undefined; top = stack.pop()) out.push(`</${top}>`)
  const html = out.join('')
  return html.includes('<') ? html : plainToHtml(decode(html))
}

/** Chữ thuần của bản HTML (kiểm tra rỗng, đếm độ dài). */
export function htmlToText(html: string): string {
  const spaced = sanitizeHtml(html).replace(/<\/(p|li|h[2-4]|blockquote|tr)>|<br>|<hr>/g, '\n')
  return decode(spaced.replace(/<[^>]+>/g, ''))
    .replace(/[ \t]+/g, ' ')
    .replace(/\n\s*\n+/g, '\n')
    .trim()
}
