import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { enabledChannels, filterConversations, maskPhone, unreadTotal } from '../../modules/omnichannel/logic'
import { omnichannelRoutes } from '../../modules/omnichannel/routes'
import type { Conversation } from '../../modules/omnichannel/types'

const c = (o: Partial<Conversation>): Conversation => ({ name: 'n', channel: 'zalo', contact_name: 'An', status: 'OPEN', assigned_to: '', unread: 0, phone: '', ...o })

describe('omnichannel logic', () => {
  it('kênh tắt bị loại khỏi danh sách', () => {
    const en = enabledChannels({ facebook: false })
    expect(en).not.toContain('facebook')
    const items = [c({ name: 'a', channel: 'zalo' }), c({ name: 'b', channel: 'facebook' })]
    const out = filterConversations(items, { status: 'ALL', channel: 'ALL', query: '' }, en)
    expect(out.map((x) => x.name)).toEqual(['a'])
  })

  it('lọc theo trạng thái và từ khoá', () => {
    const items = [c({ name: 'a', contact_name: 'Lan' }), c({ name: 'b', status: 'DONE', contact_name: 'Lan' })]
    expect(filterConversations(items, { status: 'DONE', channel: 'ALL', query: 'lan' }, enabledChannels({}))).toHaveLength(1)
  })

  it('che SĐT: không để lộ quá 3 số cuối', () => {
    expect(maskPhone('0912345678')).toBe('*******678')
    expect(maskPhone('12')).toBe('')
  })

  it('property: tổng unread không âm', () => {
    fc.assert(fc.property(fc.array(fc.integer({ min: -5, max: 50 })), (ns) => unreadTotal(ns.map((u) => c({ unread: u }))) >= 0))
  })

  it('route gắn module', () => {
    expect(omnichannelRoutes[0]?.meta?.module).toBe('mod_omnichannel')
  })
})
