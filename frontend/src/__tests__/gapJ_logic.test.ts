import { describe, expect, it } from 'vitest'
import { ago, fmtVnd, notConfiguredText, statusTone, validAmount } from '../modules/omnichannel/logic'
import { actionsFor, audienceLabel } from '../modules/collab/knowledgeLogic'
import type { KbArticle } from '../modules/collab/knowledgeApi'

const art = (over: Partial<KbArticle>): KbArticle => ({
  name: 'K1', title: 't', status: 'draft', category: '', tags: '', slug: 't', is_public: false, audience: 'internal',
  owner: 'a@x', submitted_by: '', reviewed_by: '', review_note: '', published_at: '', modified: '', ...over,
})

describe('hộp thư: logic', () => {
  it('validAmount chỉ nhận số nguyên dương trong giới hạn', () => {
    expect(validAmount('1500000')).toBe(true)
    for (const bad of ['', '0', '-5', '1.5', 'abc', '1e9', '1000000000000']) expect(validAmount(bad)).toBe(false)
  })
  it('ago làm tròn xuống theo đơn vị', () => {
    const now = new Date('2026-12-10T10:00:00')
    expect(ago('2026-12-10 09:59:40', now)).toBe('vừa xong')
    expect(ago('2026-12-10 09:15:00', now)).toBe('45 phút')
    expect(ago('2026-12-10 05:00:00', now)).toBe('5 giờ')
    expect(ago('2026-12-07 10:00:00', now)).toBe('3 ngày')
    expect(ago('x', now)).toBe('')
  })
  it('báo trung thực khi chưa cấu hình', () => {
    expect(notConfiguredText('ERR_OMNI_PAYMENT_NOT_CONFIGURED')).toContain('PayOS')
    expect(notConfiguredText('ERR_INTEGRATION_NOT_CONFIGURED')).toContain('khoá')
    expect(notConfiguredText('ERR_X')).toBeNull()
  })
  it('tone và tiền', () => {
    expect(statusTone('WAITING_CUSTOMER')).toBe('warning')
    expect(fmtVnd('1500000')).toContain('₫')
    expect(fmtVnd('x')).toBe('—')
  })
})

describe('tri thức: nút theo vai trò', () => {
  it('tác giả gửi duyệt nhưng không tự duyệt', () => {
    const a = actionsFor(art({ status: 'pending_review', submitted_by: 'a@x' }), 'a@x', true, true, true)
    expect(a.approve).toBe(false)
    expect(a.edit).toBe(false) // chờ duyệt không sửa
    expect(actionsFor(art({}), 'a@x', false, true, true).submit).toBe(true)
  })
  it('người duyệt độc lập duyệt được; bài xuất bản không xoá', () => {
    const p = art({ status: 'pending_review', submitted_by: 'a@x' })
    expect(actionsFor(p, 'boss@x', true, true, true).approve).toBe(true)
    expect(actionsFor(p, 'boss@x', false, true, true).approve).toBe(false)
    const pub = art({ status: 'published' })
    const acts = actionsFor(pub, 'boss@x', true, true, true)
    expect(acts.remove).toBe(false)
    expect(acts.archive).toBe(true)
  })
  it('nhãn đối tượng chỉ cho bài đã xuất bản', () => {
    expect(audienceLabel(art({ status: 'draft' }))).toBe('')
    expect(audienceLabel(art({ status: 'published', is_public: true }))).toContain('Công khai')
    expect(audienceLabel(art({ status: 'published' }))).toContain('nội bộ')
  })
})
