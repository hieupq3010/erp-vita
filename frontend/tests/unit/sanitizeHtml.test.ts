import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { htmlToText, safeHref, sanitizeHtml } from '../../src/core/sanitizeHtml'

describe('sanitizeHtml: chặn nội dung chủ động', () => {
  it('bỏ script/handler/ảnh, giữ chữ', () => {
    const out = sanitizeHtml('<p onclick="x()">Chào<script>alert(1)</script></p><img src=x onerror=y>')
    expect(out).toBe('<p>Chào</p>')
  })

  it.each(['javascript:alert(1)', 'JaVaScRiPt:x', 'data:text/html,x', 'vbscript:x', ' java\tscript:x', '//evil.example'])('chặn href %s', (href) => {
    expect(safeHref(href)).toBeNull()
    expect(sanitizeHtml(`<a href="${href}">x</a>`)).toBe('<a>x</a>')
  })

  it('giữ liên kết an toàn và thêm rel/target, bỏ style', () => {
    const out = sanitizeHtml('<a href="https://vita.example/x" style="color:red">t</a>')
    expect(out).toBe('<a href="https://vita.example/x" target="_blank" rel="noopener noreferrer">t</a>')
  })

  it('cân thẻ và bọc đoạn cho chữ thuần', () => {
    expect(sanitizeHtml('<p><strong>a')).toBe('<p><strong>a</strong></p>')
    expect(sanitizeHtml('dòng một\n\ndòng hai')).toBe('<p>dòng một</p><p>dòng hai</p>')
  })

  it('colspan chỉ nhận số', () => {
    expect(sanitizeHtml('<table><tr><td colspan="2" onclick="x">a</td><td colspan="abc">b</td></tr></table>')).toBe('<table><tr><td colspan="2">a</td><td>b</td></tr></table>')
  })

  it('htmlToText', () => {
    expect(htmlToText('<p>Xin <b>chào</b></p><ul><li>a</li></ul>').split(/\s+/)).toEqual(['Xin', 'chào', 'a'])
    expect(htmlToText('<p> </p>')).toBe('')
  })

  it('tính chất: idempotent và không có nội dung chủ động', () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 300 }), (raw) => {
        const once = sanitizeHtml(raw)
        expect(sanitizeHtml(once)).toBe(once)
        expect(once.toLowerCase()).not.toMatch(/<script|<iframe|onerror|javascript:/)
      }),
      { numRuns: 200 },
    )
  })

  it('tính chất: hỗn hợp thẻ độc vẫn an toàn', () => {
    const parts = ['<p>', '</p>', '<b>', '</b>', '<script>', '</script>', 'x', "<a href='javascript:1'>", '</a>', '<ul>', '<li>', '</ul>', '<img src=x onerror=1>']
    fc.assert(
      fc.property(fc.array(fc.constantFrom(...parts), { maxLength: 30 }), (xs) => {
        const out = sanitizeHtml(xs.join('')).toLowerCase()
        expect(out).not.toMatch(/<script|javascript:|<img|onerror/)
      }),
      { numRuns: 150 },
    )
  })
})
